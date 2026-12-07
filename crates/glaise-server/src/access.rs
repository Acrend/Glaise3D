//! The access gate (ADR 0027): one token opens the application to another machine.
//!
//! The rules (when the gate is on, who is kept waiting, which writes are refused) are in
//! `glaise_core::access`. This module holds what they need at run time, serves the three routes
//! of `/api/v1/access`, and puts two checks in front of the rest of the API:
//!
//! - [`refuse_foreign_hosts`], on every route under `/api/v1`: with the gate open, a request
//!   must name this machine in `Host` (DNS rebinding);
//! - [`refuse_other_sites`], on every route under `/api/v1`, gate on or off;
//! - [`require_session`], on every route under `/api/v1` except the three of this module.
//!
//! The token is given once; the answer is a cookie that holds a random session identifier.
//! Sessions live in memory only, so a restart of the control plane ends them all. A request
//! is checked when it arrives; the event stream, which stays open, ends with its session
//! ([`session_ended`]).

use std::collections::VecDeque;
use std::future::Future;
use std::net::SocketAddr;
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::Duration;

use axum::extract::{ConnectInfo, Request, State};
use axum::http::header::{COOKIE, HOST, ORIGIN, RETRY_AFTER, SET_COOKIE};
use axum::http::{HeaderMap, Method, StatusCode};
use axum::middleware::Next;
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use axum::{Json, Router};
use glaise_core::access::{Attempts, Gate, host_allowed, same_token, sent_by_another_site};
use glaise_protocol::api::{AccessRequest, AccessState, ApiError};
use glaise_protocol::common::{ErrorCode, ErrorInfo};
use tokio::sync::watch;
use tokio::time::Instant;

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
    /// Host names served with the gate open, beside `localhost` and the loopback addresses.
    allowed_hosts: Vec<String>,
    attempts: Mutex<Attempts>,
    sessions: Mutex<Sessions>,
    /// Told whenever a session is given or ended, so that open event streams look again.
    sessions_changed: watch::Sender<()>,
    /// The start of the monotonic clock the rules count seconds on (tokio's, which tests can
    /// move forward).
    started: Instant,
}

impl Access {
    pub fn new(gate: Gate, allowed_hosts: Vec<String>) -> Self {
        Self {
            gate,
            allowed_hosts,
            attempts: Mutex::default(),
            sessions: Mutex::default(),
            sessions_changed: watch::Sender::new(()),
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

    /// Gives a session; a sixty-fifth one ends the oldest.
    fn add_session(&self, id: String) {
        let pushed_out = self.sessions().add(id, self.now());
        if pushed_out {
            self.sessions_changed.send_replace(());
        }
    }

    fn end_session(&self, id: &str) {
        let removed = self.sessions().remove(id);
        if removed {
            self.sessions_changed.send_replace(());
        }
    }
}

/// The session an event stream was opened with: the stream ends with it.
///
/// Without that, a tab left open after "leave", or a stolen cookie past its expiry, would keep
/// receiving every prompt and every job. With the gate open there is no session, and the stream
/// never ends for this reason.
#[derive(Clone)]
pub(crate) struct StreamSession {
    access: Arc<Access>,
    /// `None` when the gate is open.
    id: Option<String>,
}

impl StreamSession {
    pub(crate) fn of(access: Arc<Access>, headers: &HeaderMap) -> Self {
        let id = session_of(headers).filter(|_| access.required()).map(str::to_owned);
        Self { access, id }
    }

    /// Whether the stream may still send. Checked before each event, so that no event leaves
    /// after its session ended, even one published at that very moment.
    pub(crate) fn is_live(&self) -> bool {
        self.id.as_deref().is_none_or(|id| self.access.sessions().is_live(id, self.access.now()))
    }

    /// Completes when the session ends, so that an idle stream closes too: at once when its
    /// browser leaves or a newer session pushes it out, at the second it expires otherwise.
    pub(crate) fn ended(&self) -> impl Future<Output = ()> + Send + use<> {
        let mut changes = self.access.sessions_changed.subscribe();
        let (access, id) = (Arc::clone(&self.access), self.id.clone());
        async move {
            let Some(id) = id else { return std::future::pending().await };
            loop {
                let Some(made) = access.sessions().made(&id, access.now()) else { return };
                let expires = access.started + Duration::from_secs(made + SESSION_LIFE_SECONDS);
                tokio::select! {
                    changed = changes.changed() => {
                        if changed.is_err() {
                            return;
                        }
                    }
                    () = tokio::time::sleep_until(expires) => {}
                }
            }
        }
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
    /// Answers whether one was dropped.
    fn add(&mut self, id: String, now: u64) -> bool {
        self.forget_old(now);
        let full = self.live.len() >= MAX_SESSIONS;
        if full {
            self.live.pop_front();
        }
        self.live.push_back((id, now));
        full
    }

    fn is_live(&mut self, id: &str, now: u64) -> bool {
        self.made(id, now).is_some()
    }

    /// The second a live session was made, or `None` when it is not live.
    fn made(&mut self, id: &str, now: u64) -> Option<u64> {
        self.forget_old(now);
        self.live.iter().find(|(live, _)| live == id).map(|(_, made)| *made)
    }

    /// Ends a session; answers whether there was one.
    fn remove(&mut self, id: &str) -> bool {
        let before = self.live.len();
        self.live.retain(|(live, _)| live != id);
        self.live.len() < before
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
    access.add_session(id);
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
        app.access.end_session(id);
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

/// Refuses, when the gate is open, a request sent under a host name that is not this machine's:
/// a page of another site whose name was rebound to 127.0.0.1 would otherwise use the API.
pub(crate) async fn refuse_foreign_hosts(
    State(app): State<Arc<App>>,
    request: Request,
    next: Next,
) -> Response {
    let access = &app.access;
    // A `Host` that is not plain text names no machine: it is compared as an empty name.
    let host = host_of(&request).map(|host| host.unwrap_or(""));
    if host_allowed(&access.gate, host, &access.allowed_hosts) {
        return next.run(request).await;
    }
    Failure::new(
        StatusCode::FORBIDDEN,
        ErrorCode::Forbidden,
        "this request names another host than this machine: without an access token, use \
         localhost or 127.0.0.1, or add the name to GLAISE_ALLOWED_HOSTS",
    )
    .into_response()
}

/// The `Host` of a request: `None` when it has none, `Some(None)` when it is not plain text.
/// HTTP/2 carries the host in the address of the request instead of a header.
fn host_of(request: &Request) -> Option<Option<&str>> {
    match request.headers().get(HOST) {
        Some(value) => Some(value.to_str().ok()),
        None => request.uri().authority().map(|authority| Some(authority.as_str())),
    }
}

/// Refuses a request that changes something and was sent by a page of another site.
pub(crate) async fn refuse_other_sites(request: Request, next: Next) -> Response {
    let headers = request.headers();
    let read_only = matches!(*request.method(), Method::GET | Method::HEAD | Method::OPTIONS);
    // An `Origin` that is not plain text cannot name this host: it is compared as `null`.
    let origin = headers.get(ORIGIN).map(|value| value.to_str().unwrap_or("null"));
    let host = host_of(&request).flatten();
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

    /// Lets the tasks that can run do so, without letting the paused clock move.
    async fn let_tasks_run() {
        for _ in 0..10 {
            tokio::task::yield_now().await;
        }
    }

    #[tokio::test(start_paused = true)]
    async fn an_idle_stream_ends_at_the_second_its_session_expires() {
        let access = Arc::new(Access::new(Gate::Token("a token".into()), Vec::new()));
        access.add_session("a".into());
        let mut headers = HeaderMap::new();
        headers.insert(COOKIE, HeaderValue::from_static("glaise_session=a"));
        let session = StreamSession::of(Arc::clone(&access), &headers);
        let ended = tokio::spawn(session.ended());

        tokio::time::advance(Duration::from_secs(SESSION_LIFE_SECONDS - 1)).await;
        let_tasks_run().await;
        assert!(session.is_live() && !ended.is_finished(), "one second before expiry");
        tokio::time::advance(Duration::from_secs(1)).await;
        let_tasks_run().await;
        assert!(!session.is_live() && ended.is_finished(), "at expiry");
    }

    #[tokio::test]
    async fn only_a_session_that_ends_wakes_the_streams() {
        let access = Access::new(Gate::Token("a token".into()), Vec::new());
        let changes = access.sessions_changed.subscribe();
        access.add_session("a".into());
        access.end_session("unknown");
        assert!(!changes.has_changed().unwrap(), "nothing ended");
        access.end_session("a");
        assert!(changes.has_changed().unwrap());
    }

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
