//! The access gate (ADR 0027): one token opens the application to another machine.
//!
//! The rules (when the gate is on, who is kept waiting, which writes are refused) are in
//! `glaise_core::access`. This module holds what they need at run time, serves the three routes
//! of `/api/v1/access`, and puts two checks in front of the rest of the API:
//!
//! - [`refuse_other_sites`], on every route under `/api/v1`, gate on or off;
//! - [`require_session`], on every route under `/api/v1` except the three of this module.
//!
//! The token is given once; the answer is a cookie that holds a random session identifier.
//! Sessions live in memory only, so a restart of the control plane ends them all.

use std::collections::VecDeque;
use std::net::SocketAddr;
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::Instant;

use axum::extract::{ConnectInfo, Request, State};
use axum::http::header::{COOKIE, HOST, ORIGIN, RETRY_AFTER, SET_COOKIE};
use axum::http::{HeaderMap, Method, StatusCode};
use axum::middleware::Next;
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use axum::{Json, Router};
use glaise_core::access::{Attempts, Gate, same_token, sent_by_another_site};
use glaise_protocol::api::{AccessRequest, AccessState, ApiError};
use glaise_protocol::common::{ErrorCode, ErrorInfo};

use crate::api::Failure;
use crate::app::App;

/// Name of the cookie that carries the session identifier.
const COOKIE_NAME: &str = "glaise_session";
/// Sessions kept at most. A sixty-fifth one pushes the oldest out: a person who sent the right
/// token from many browsers types it again in the first one.
pub const MAX_SESSIONS: usize = 64;
/// How long a session lasts, in seconds: thirty days, the `Max-Age` of its cookie too.
const SESSION_LIFE_SECONDS: u64 = 30 * 24 * 60 * 60;
/// Random bytes in a session identifier: far too many to guess.
const SESSION_BYTES: usize = 32;

/// What the gate needs at run time: whether it is on, the wrong tokens it has seen, the sessions
/// it has given.
pub struct Access {
    gate: Gate,
    attempts: Mutex<Attempts>,
    sessions: Mutex<Sessions>,
    /// The start of the monotonic clock the rules count seconds on.
    started: Instant,
}

impl Access {
    pub fn new(gate: Gate) -> Self {
        Self {
            gate,
            attempts: Mutex::default(),
            sessions: Mutex::default(),
            started: Instant::now(),
        }
    }

    /// True when the control plane was started with a token.
    pub fn required(&self) -> bool {
        matches!(self.gate, Gate::Token(_))
    }

    /// Whether a request with these headers may use the API.
    fn granted(&self, headers: &HeaderMap) -> bool {
        match self.gate {
            Gate::Open => true,
            Gate::Token(_) => {
                session_of(headers).is_some_and(|id| self.sessions().is_live(id, self.now()))
            }
        }
    }

    fn now(&self) -> u64 {
        self.started.elapsed().as_secs()
    }

    fn attempts(&self) -> MutexGuard<'_, Attempts> {
        self.attempts.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    fn sessions(&self) -> MutexGuard<'_, Sessions> {
        self.sessions.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }
}

/// The live sessions, oldest first, each with the second it was made.
///
/// Identifiers are random, so they are kept and compared as they are: knowing how much of one
/// matches tells nothing about another.
#[derive(Debug, Default)]
struct Sessions {
    live: VecDeque<(String, u64)>,
}

impl Sessions {
    /// Keeps a new session, dropping the oldest one when [`MAX_SESSIONS`] are already kept.
    fn add(&mut self, id: String, now: u64) {
        self.forget_old(now);
        if self.live.len() >= MAX_SESSIONS {
            self.live.pop_front();
        }
        self.live.push_back((id, now));
    }

    fn is_live(&mut self, id: &str, now: u64) -> bool {
        self.forget_old(now);
        self.live.iter().any(|(live, _)| live == id)
    }

    fn remove(&mut self, id: &str) {
        self.live.retain(|(live, _)| live != id);
    }

    fn forget_old(&mut self, now: u64) {
        while self.live.front().is_some_and(|(_, made)| made + SESSION_LIFE_SECONDS <= now) {
            self.live.pop_front();
        }
    }
}

/// A new session identifier: random bytes from the operating system, written in hexadecimal.
fn new_session_id() -> Result<String, getrandom::Error> {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut bytes = [0_u8; SESSION_BYTES];
    getrandom::fill(&mut bytes)?;
    let mut id = String::with_capacity(SESSION_BYTES * 2);
    for byte in bytes {
        id.push(char::from(HEX[usize::from(byte >> 4)]));
        id.push(char::from(HEX[usize::from(byte & 0x0f)]));
    }
    Ok(id)
}

/// The session identifier the request carries in its cookie, if any.
fn session_of(headers: &HeaderMap) -> Option<&str> {
    headers
        .get_all(COOKIE)
        .iter()
        .filter_map(|value| value.to_str().ok())
        .flat_map(|cookies| cookies.split(';'))
        .find_map(|pair| pair.trim().strip_prefix(COOKIE_NAME)?.strip_prefix('='))
        .filter(|id| !id.is_empty())
}

/// The `Set-Cookie` value that gives a session, or that ends one when `id` is empty.
///
/// `Secure` is added when a proxy says the browser reached it over HTTPS: the browser then never
/// sends the cookie over plain HTTP. Without such a proxy the connection is plain HTTP, where a
/// `Secure` cookie would not be sent back at all.
fn session_cookie(headers: &HeaderMap, id: &str) -> String {
    let max_age = if id.is_empty() { 0 } else { SESSION_LIFE_SECONDS };
    let mut cookie =
        format!("{COOKIE_NAME}={id}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}");
    let over_https = headers
        .get("x-forwarded-proto")
        .and_then(|value| value.to_str().ok())
        .and_then(|protocols| protocols.split(',').next())
        .is_some_and(|protocol| protocol.trim().eq_ignore_ascii_case("https"));
    if over_https {
        cookie.push_str("; Secure");
    }
    cookie
}

/// The three routes served without a session.
pub(crate) fn routes() -> Router<Arc<App>> {
    Router::new().route("/api/v1/access", get(access_state).post(enter).delete(leave))
}

/// Whether a token is required, and whether this client has a session. Served without one.
#[utoipa::path(get, path = "/api/v1/access", tag = "access", responses((status = 200, body = AccessState)))]
pub(crate) async fn access_state(
    State(app): State<Arc<App>>,
    headers: HeaderMap,
) -> Json<AccessState> {
    let access = &app.access;
    Json(AccessState { required: access.required(), granted: access.granted(&headers) })
}

/// Gives the access token once, for a session held in a cookie (`glaise_session`).
///
/// Five wrong tokens from one address, or thirty from all addresses together, within ten
/// minutes, and the next ones are not compared: the answer is 429 with the seconds to wait. A
/// session that already exists keeps working meanwhile. When no token is required, the answer
/// is 204 and no cookie.
#[utoipa::path(
    post, path = "/api/v1/access", tag = "access", request_body = AccessRequest,
    responses(
        (status = 204, description = "The token is right, or none is required",
            headers(("Set-Cookie" = String, description = "The session, when a token is required: `glaise_session=…; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000`"))),
        (status = 401, body = ApiError, description = "Wrong token"),
        (status = 429, body = ApiError, description = "Too many wrong tokens: this one was not compared",
            headers(("Retry-After" = u64, description = "Seconds to wait")))
    )
)]
pub(crate) async fn enter(
    State(app): State<Arc<App>>,
    ConnectInfo(peer): ConnectInfo<SocketAddr>,
    headers: HeaderMap,
    Json(request): Json<AccessRequest>,
) -> Response {
    let access = &app.access;
    let Gate::Token(token) = &access.gate else {
        return StatusCode::NO_CONTENT.into_response();
    };
    // The address of the connection itself. A header such as `X-Forwarded-For` is written by
    // the client and would let it choose a fresh address for every guess.
    let client = peer.ip().to_string();
    let now = access.now();
    {
        // Held from the question to the answer, so that parallel guesses cannot all slip
        // through before the first of them is counted.
        let mut attempts = access.attempts();
        if let Some(seconds) = attempts.wait(&client, now) {
            let message = format!("too many wrong access tokens: try again in {seconds} seconds");
            let body = ApiError { error: ErrorInfo::new(ErrorCode::TooManyAttempts, message) };
            let retry_after = [(RETRY_AFTER, seconds.to_string())];
            return (StatusCode::TOO_MANY_REQUESTS, retry_after, Json(body)).into_response();
        }
        if !same_token(&request.token, token) {
            attempts.failed(&client, now);
            return Failure::new(
                StatusCode::UNAUTHORIZED,
                ErrorCode::Unauthorized,
                "wrong access token",
            )
            .into_response();
        }
        attempts.succeeded(&client);
    }
    let id = match new_session_id() {
        Ok(id) => id,
        Err(error) => {
            tracing::error!(%error, "the operating system gave no random bytes for a session");
            return Failure::new(
                StatusCode::INTERNAL_SERVER_ERROR,
                ErrorCode::Internal,
                "internal error, see the server log",
            )
            .into_response();
        }
    };
    let cookie = session_cookie(&headers, &id);
    access.sessions().add(id, now);
    (StatusCode::NO_CONTENT, [(SET_COOKIE, cookie)]).into_response()
}

/// Ends the session of this browser. Served without one: ending nothing is not an error.
#[utoipa::path(
    delete, path = "/api/v1/access", tag = "access",
    responses((status = 204, description = "The session is over",
        headers(("Set-Cookie" = String, description = "A cookie that expires at once"))))
)]
pub(crate) async fn leave(State(app): State<Arc<App>>, headers: HeaderMap) -> Response {
    if let Some(id) = session_of(&headers) {
        app.access.sessions().remove(id);
    }
    (StatusCode::NO_CONTENT, [(SET_COOKIE, session_cookie(&headers, ""))]).into_response()
}

/// Refuses, when the gate is on, a request that carries no live session.
pub(crate) async fn require_session(
    State(app): State<Arc<App>>,
    request: Request,
    next: Next,
) -> Response {
    if app.access.granted(request.headers()) {
        return next.run(request).await;
    }
    Failure::new(
        StatusCode::UNAUTHORIZED,
        ErrorCode::Unauthorized,
        "this request needs a session: send the access token to POST /api/v1/access",
    )
    .into_response()
}

/// Refuses a request that changes something and was sent by a page of another site.
pub(crate) async fn refuse_other_sites(request: Request, next: Next) -> Response {
    let headers = request.headers();
    let read_only = matches!(*request.method(), Method::GET | Method::HEAD | Method::OPTIONS);
    // An `Origin` that is not plain text cannot name this host: it is compared as `null`.
    let origin = headers.get(ORIGIN).map(|value| value.to_str().unwrap_or("null"));
    // HTTP/2 carries the host in the address of the request instead of a header.
    let host = headers
        .get(HOST)
        .and_then(|value| value.to_str().ok())
        .or_else(|| request.uri().authority().map(|authority| authority.as_str()));
    if sent_by_another_site(read_only, origin, host) {
        return Failure::new(
            StatusCode::FORBIDDEN,
            ErrorCode::Forbidden,
            "a request that changes something was sent by a page of another site",
        )
        .into_response();
    }
    next.run(request).await
}

#[cfg(test)]
mod tests {
    use axum::http::{HeaderName, HeaderValue};

    use super::*;

    const DAY: u64 = 24 * 60 * 60;

    #[test]
    fn a_session_lives_thirty_days() {
        let mut sessions = Sessions::default();
        sessions.add("a".into(), 10);
        assert!(sessions.is_live("a", 10 + 30 * DAY - 1));
        assert!(!sessions.is_live("b", 10), "an identifier that was never given");
        assert!(!sessions.is_live("a", 10 + 30 * DAY));
        assert!(sessions.live.is_empty(), "an expired session is forgotten");
    }

    #[test]
    fn the_sixty_fifth_session_pushes_the_oldest_out() {
        let mut sessions = Sessions::default();
        for number in 0..MAX_SESSIONS {
            sessions.add(number.to_string(), 0);
        }
        assert!(sessions.is_live("0", 0));
        sessions.add("new".into(), 1);
        assert_eq!(sessions.live.len(), MAX_SESSIONS);
        assert!(!sessions.is_live("0", 1));
        assert!(sessions.is_live("1", 1));
        assert!(sessions.is_live("new", 1));
    }

    #[test]
    fn a_removed_session_is_over_and_the_others_stay() {
        let mut sessions = Sessions::default();
        sessions.add("a".into(), 0);
        sessions.add("b".into(), 0);
        sessions.remove("a");
        sessions.remove("never given");
        assert!(!sessions.is_live("a", 0));
        assert!(sessions.is_live("b", 0));
    }

    #[test]
    fn identifiers_are_long_random_and_plain_hexadecimal() {
        let first = new_session_id().expect("random bytes");
        let second = new_session_id().expect("random bytes");
        assert_eq!(first.len(), 64);
        assert!(first.bytes().all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase()));
        assert_ne!(first, second);
    }

    #[test]
    fn the_session_is_read_among_other_cookies() {
        let mut headers = HeaderMap::new();
        assert_eq!(session_of(&headers), None);
        headers.append(COOKIE, HeaderValue::from_static("theme=dark; glaise_sessionx=no"));
        assert_eq!(session_of(&headers), None);
        headers.append(COOKIE, HeaderValue::from_static("a=1;  glaise_session=abc ; b=2"));
        assert_eq!(session_of(&headers), Some("abc"));
        let empty = HeaderMap::from_iter([(COOKIE, HeaderValue::from_static("glaise_session="))]);
        assert_eq!(session_of(&empty), None);
    }

    #[test]
    fn the_cookie_is_secure_only_behind_a_proxy_that_speaks_https() {
        let plain = HeaderMap::new();
        assert_eq!(
            session_cookie(&plain, "abc"),
            "glaise_session=abc; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000"
        );
        assert_eq!(
            session_cookie(&plain, ""),
            "glaise_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"
        );
        let proxied = HeaderMap::from_iter([(
            HeaderName::from_static("x-forwarded-proto"),
            HeaderValue::from_static("HTTPS"),
        )]);
        assert!(session_cookie(&proxied, "abc").ends_with("; Max-Age=2592000; Secure"));
    }
}
