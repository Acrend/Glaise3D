//! The access gate (ADR 0027) and the other defences against pages of other sites, driven
//! through the public HTTP API.
//!
//! Each test starts its own control plane, without workers: the gate stands in front of every
//! route, so `GET /api/v1/system` is enough to see whether a request was let through. The
//! client keeps no cookies by itself: each test reads `Set-Cookie` and sends `Cookie` by hand,
//! to check exactly what the server says.

use std::net::SocketAddr;
use std::path::Path;
use std::time::Duration;

use glaise_protocol::api::{AccessState, ApiError};
use glaise_protocol::common::ErrorCode;
use glaise_server::app::{App, serve};
use glaise_server::config::ServeConfig;
use reqwest::StatusCode;
use reqwest::header::{COOKIE, HOST, ORIGIN, RETRY_AFTER, SET_COOKIE};
use serde_json::json;
use tempfile::TempDir;
use tokio::net::TcpListener;
use tokio::sync::oneshot;

const TOKEN: &str = "correct-horse-battery-staple";
/// What the cookie of a session says beside its identifier, as ADR 0027 asks.
const COOKIE_ATTRIBUTES: &str = "; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000";

fn config(data_dir: &Path, listen: SocketAddr, token: Option<&str>) -> ServeConfig {
    ServeConfig {
        listen,
        data_dir: data_dir.to_path_buf(),
        workers: Vec::new(),
        ui_dir: Some(data_dir.join("ui")),
        prototype_library: None,
        vram_budget_mb: Some(16_000),
        ram_budget_mb: Some(64_000),
        poll_ms: 20,
        worker_grace_s: 1,
        access_token: token.map(str::to_owned),
        hugging_face_token: None,
        published_address: Some(if token.is_some() { "0.0.0.0" } else { "127.0.0.1" }.into()),
        allowed_hosts: vec!["glaise".into()],
    }
}

/// One control plane, stopped when the value is dropped.
struct Plane {
    address: SocketAddr,
    http: reqwest::Client,
    _data_dir: TempDir,
    _stop: oneshot::Sender<()>,
}

impl Plane {
    /// A control plane with the gate on when `token` is given, serving a one-page interface.
    async fn start(token: Option<&str>) -> Self {
        let data_dir = TempDir::new().expect("temporary data directory");
        let ui = data_dir.path().join("ui");
        std::fs::create_dir_all(&ui).expect("interface folder");
        std::fs::write(ui.join("index.html"), "<!doctype html><title>Glaise3D</title>")
            .expect("interface page");
        let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind the control plane");
        let address = listener.local_addr().expect("control plane address");
        let app = App::new(config(data_dir.path(), address, token)).expect("start");
        let (stop, stopped) = oneshot::channel::<()>();
        tokio::spawn(serve(app, listener, async move {
            let _ = stopped.await;
        }));
        Self { address, http: reqwest::Client::new(), _data_dir: data_dir, _stop: stop }
    }

    fn url(&self, path: &str) -> String {
        format!("http://{}{path}", self.address)
    }

    /// The `Origin` a page of the interface itself would send.
    fn own_origin(&self) -> String {
        format!("http://{}", self.address)
    }

    async fn get(&self, path: &str, session: Option<&str>) -> reqwest::Response {
        let mut request = self.http.get(self.url(path));
        if let Some(session) = session {
            request = request.header(COOKIE, session);
        }
        request.send().await.expect("request")
    }

    async fn status(&self, path: &str, session: Option<&str>) -> StatusCode {
        self.get(path, session).await.status()
    }

    async fn access(&self, session: Option<&str>) -> AccessState {
        let response = self.get("/api/v1/access", session).await;
        assert_eq!(response.status(), StatusCode::OK);
        response.json().await.expect("an access state")
    }

    async fn enter(&self, token: &str) -> reqwest::Response {
        let request = self.http.post(self.url("/api/v1/access")).json(&json!({ "token": token }));
        request.send().await.expect("request")
    }

    /// Sends the right token and answers the `Cookie` header that carries the new session.
    async fn session(&self) -> String {
        let response = self.enter(TOKEN).await;
        assert_eq!(response.status(), StatusCode::NO_CONTENT);
        cookie_of(&response)
    }
}

/// The `name=value` part of the `Set-Cookie` header of an answer.
fn cookie_of(response: &reqwest::Response) -> String {
    let set = set_cookie(response).expect("a Set-Cookie header");
    set.split(';').next().expect("a name and a value").to_owned()
}

fn set_cookie(response: &reqwest::Response) -> Option<String> {
    let value = response.headers().get(SET_COOKIE)?;
    Some(value.to_str().expect("a readable cookie").to_owned())
}

async fn error_code(response: reqwest::Response) -> ErrorCode {
    response.json::<ApiError>().await.expect("an error body").error.code
}

#[tokio::test]
async fn an_open_gate_serves_everything_and_asks_for_nothing() {
    let plane = Plane::start(None).await;
    assert_eq!(plane.access(None).await, AccessState { required: false, granted: true });
    assert_eq!(plane.status("/api/v1/system", None).await, StatusCode::OK);
    assert_eq!(plane.status("/api/v1/events", None).await, StatusCode::OK);
    assert_eq!(plane.status("/api/v1/openapi.json", None).await, StatusCode::OK);
    // No such file, and nothing else in the way.
    assert_eq!(
        plane.status("/api/v1/files/jobs/none/image.png", None).await,
        StatusCode::NOT_FOUND
    );

    let entered = plane.enter("anything at all").await;
    assert_eq!(entered.status(), StatusCode::NO_CONTENT);
    assert_eq!(set_cookie(&entered), None, "no session is made when none is needed");
}

#[tokio::test]
async fn a_closed_gate_serves_only_the_interface_and_the_access_routes() {
    let plane = Plane::start(Some(TOKEN)).await;
    assert_eq!(plane.access(None).await, AccessState { required: true, granted: false });
    for path in [
        "/api/v1/system",
        "/api/v1/events",
        "/api/v1/files/jobs/none/image.png",
        "/api/v1/openapi.json",
        "/api/v1/no-such-endpoint",
    ] {
        let response = plane.get(path, None).await;
        assert_eq!(response.status(), StatusCode::UNAUTHORIZED, "{path}");
        assert_eq!(error_code(response).await, ErrorCode::Unauthorized, "{path}");
    }
    let created = plane
        .http
        .post(plane.url("/api/v1/jobs"))
        .json(&json!({ "task": "image.generate", "params": {} }))
        .send()
        .await
        .expect("request");
    assert_eq!(created.status(), StatusCode::UNAUTHORIZED);

    assert_eq!(plane.status("/healthz", None).await, StatusCode::OK);
    assert_eq!(plane.status("/", None).await, StatusCode::OK);
    assert_eq!(plane.status("/library", None).await, StatusCode::OK, "a page of the interface");
    let forgotten = plane.http.delete(plane.url("/api/v1/access")).send().await.expect("request");
    assert_eq!(forgotten.status(), StatusCode::NO_CONTENT);
}

#[tokio::test]
async fn the_right_token_gives_a_session_that_opens_the_api_until_it_ends() {
    let plane = Plane::start(Some(TOKEN)).await;
    let wrong = plane.enter("correct-horse-battery-stapler").await;
    assert_eq!(wrong.status(), StatusCode::UNAUTHORIZED);
    assert_eq!(set_cookie(&wrong), None);
    assert_eq!(error_code(wrong).await, ErrorCode::Unauthorized);

    let entered = plane.enter(TOKEN).await;
    assert_eq!(entered.status(), StatusCode::NO_CONTENT);
    let set = set_cookie(&entered).expect("a session cookie");
    let id = set
        .strip_prefix("glaise_session=")
        .and_then(|rest| rest.strip_suffix(COOKIE_ATTRIBUTES))
        .unwrap_or_else(|| panic!("unexpected cookie {set:?}"));
    assert_eq!(id.len(), 64, "32 random bytes in hexadecimal");
    let session = cookie_of(&entered);
    assert_eq!(plane.status("/api/v1/system", Some(&session)).await, StatusCode::OK);
    assert_eq!(plane.status("/api/v1/events", Some(&session)).await, StatusCode::OK);
    assert_eq!(plane.access(Some(&session)).await, AccessState { required: true, granted: true });
    let among_others = format!("theme=atelier; {session}");
    assert_eq!(plane.status("/api/v1/system", Some(&among_others)).await, StatusCode::OK);
    let made_up = "glaise_session=0000000000000000000000000000000000000000000000000000000000000000";
    assert_eq!(plane.status("/api/v1/system", Some(made_up)).await, StatusCode::UNAUTHORIZED);

    // Behind a proxy that speaks HTTPS, the browser is told never to send the cookie in clear.
    let proxied = plane
        .http
        .post(plane.url("/api/v1/access"))
        .header("x-forwarded-proto", "https")
        .json(&json!({ "token": TOKEN }))
        .send()
        .await
        .expect("request");
    let secure = set_cookie(&proxied).expect("a session cookie");
    assert!(secure.ends_with(&format!("{COOKIE_ATTRIBUTES}; Secure")), "{secure}");

    let left = plane
        .http
        .delete(plane.url("/api/v1/access"))
        .header(COOKIE, &session)
        .send()
        .await
        .expect("request");
    assert_eq!(left.status(), StatusCode::NO_CONTENT);
    let expired = set_cookie(&left).expect("a cookie that expires");
    assert_eq!(expired, "glaise_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0");
    assert_eq!(plane.status("/api/v1/system", Some(&session)).await, StatusCode::UNAUTHORIZED);
    assert_eq!(plane.access(Some(&session)).await, AccessState { required: true, granted: false });
}

#[tokio::test]
async fn wrong_tokens_keep_the_address_waiting_but_not_a_browser_already_in() {
    let plane = Plane::start(Some(TOKEN)).await;
    let session = plane.session().await;
    for attempt in 1..=5 {
        let response = plane.enter("not-the-token-at-all").await;
        assert_eq!(response.status(), StatusCode::UNAUTHORIZED, "attempt {attempt}");
    }

    let waiting = plane.enter("not-the-token-at-all").await;
    assert_eq!(waiting.status(), StatusCode::TOO_MANY_REQUESTS);
    let retry_after: u64 = waiting
        .headers()
        .get(RETRY_AFTER)
        .expect("a Retry-After header")
        .to_str()
        .expect("plain text")
        .parse()
        .expect("a number of seconds");
    assert!((590..=600).contains(&retry_after), "{retry_after}");
    let body: ApiError = waiting.json().await.expect("an error body");
    assert_eq!(body.error.code, ErrorCode::TooManyAttempts);
    assert!(body.error.message.contains(&retry_after.to_string()), "{}", body.error.message);

    // Not even the right token is compared now.
    let right = plane.enter(TOKEN).await;
    assert_eq!(right.status(), StatusCode::TOO_MANY_REQUESTS);
    assert_eq!(set_cookie(&right), None);

    assert_eq!(plane.status("/api/v1/system", Some(&session)).await, StatusCode::OK);
}

#[tokio::test]
async fn a_write_sent_by_another_site_is_refused_with_the_gate_open_or_closed() {
    let open = Plane::start(None).await;
    let post_access = |plane: &Plane, origin: String| {
        let request = plane.http.post(plane.url("/api/v1/access")).header(ORIGIN, origin);
        request.json(&json!({ "token": TOKEN })).send()
    };
    let foreign = post_access(&open, "http://evil.example".into()).await.expect("request");
    assert_eq!(foreign.status(), StatusCode::FORBIDDEN);
    assert_eq!(error_code(foreign).await, ErrorCode::Forbidden);
    let own = post_access(&open, open.own_origin()).await.expect("request");
    assert_eq!(own.status(), StatusCode::NO_CONTENT);
    let read = open
        .http
        .get(open.url("/api/v1/system"))
        .header(ORIGIN, "http://evil.example")
        .send()
        .await
        .expect("request");
    assert_eq!(read.status(), StatusCode::OK, "a read is not refused");

    let closed = Plane::start(Some(TOKEN)).await;
    let foreign = post_access(&closed, "http://evil.example".into()).await.expect("request");
    assert_eq!(foreign.status(), StatusCode::FORBIDDEN);
    assert_eq!(set_cookie(&foreign), None);
    let session = closed.session().await;
    let deleted = closed
        .http
        .delete(closed.url("/api/v1/jobs/none"))
        .header(COOKIE, &session)
        .header(ORIGIN, "http://evil.example")
        .send()
        .await
        .expect("request");
    assert_eq!(deleted.status(), StatusCode::FORBIDDEN, "a session does not let another site in");
    let own = post_access(&closed, closed.own_origin()).await.expect("request");
    assert_eq!(own.status(), StatusCode::NO_CONTENT);
}

/// DNS rebinding: a page of `attacker.example`, whose name now leads to 127.0.0.1, sends `Host`
/// and `Origin` that agree with each other. With the gate open, only names of this machine are
/// served, reads included; with the gate on, the session is what protects the API.
#[tokio::test]
async fn an_open_gate_serves_only_the_names_of_this_machine() {
    let open = Plane::start(None).await;
    let port = open.address.port();
    let with_host = |plane: &Plane, method: reqwest::Method, path: &str, host: &str| {
        plane
            .http
            .request(method, plane.url(path))
            .header(HOST, host)
            .header(ORIGIN, format!("http://{host}"))
    };
    let attacker = format!("attacker.example:{port}");
    let budget = with_host(&open, reqwest::Method::PUT, "/api/v1/system/budget", &attacker)
        .json(&json!({ "budget": { "vram_mb": 1, "ram_mb": 1 } }))
        .send()
        .await
        .expect("request");
    assert_eq!(budget.status(), StatusCode::FORBIDDEN, "a write under a foreign name");
    assert_eq!(error_code(budget).await, ErrorCode::Forbidden);
    for path in ["/api/v1/jobs", "/api/v1/system", "/api/v1/files/jobs/none/image.png"] {
        let read = with_host(&open, reqwest::Method::GET, path, &attacker);
        let status = read.send().await.expect("request").status();
        assert_eq!(status, StatusCode::FORBIDDEN, "a read of {path} under a foreign name");
    }
    for host in [format!("localhost:{port}"), format!("127.0.0.1:{port}"), format!("glaise:{port}")]
    {
        let read = with_host(&open, reqwest::Method::GET, "/api/v1/jobs", &host);
        let status = read.send().await.expect("request").status();
        assert_eq!(status, StatusCode::OK, "{host} names this machine");
    }
    // The interface itself holds nothing private.
    let page = with_host(&open, reqwest::Method::GET, "/", &attacker).send().await;
    assert_eq!(page.expect("request").status(), StatusCode::OK);

    let closed = Plane::start(Some(TOKEN)).await;
    let session = closed.session().await;
    let read = with_host(&closed, reqwest::Method::GET, "/api/v1/jobs", "my-machine.lan:7900")
        .header(COOKIE, &session)
        .send()
        .await
        .expect("request");
    assert_eq!(read.status(), StatusCode::OK, "with a token, any name of the machine works");
}

#[tokio::test]
async fn the_sixty_fifth_session_ends_the_first() {
    let plane = Plane::start(Some(TOKEN)).await;
    let mut sessions = Vec::new();
    for _ in 0..65 {
        sessions.push(plane.session().await);
    }
    assert_eq!(plane.status("/api/v1/system", Some(&sessions[0])).await, StatusCode::UNAUTHORIZED);
    assert_eq!(plane.status("/api/v1/system", Some(&sessions[1])).await, StatusCode::OK);
    assert_eq!(plane.status("/api/v1/system", Some(&sessions[64])).await, StatusCode::OK);
}

/// Reads the first event of an open stream: the state of the workers.
async fn first_event(stream: &mut reqwest::Response) {
    assert_eq!(stream.status(), StatusCode::OK);
    let chunk = stream.chunk().await.expect("a readable stream").expect("a first event");
    assert!(String::from_utf8_lossy(&chunk).contains("event: workers"), "{chunk:?}");
}

/// Whether the stream ends within a few seconds. Nothing else is sent meanwhile: the keep-alive
/// comes every 15 s.
async fn ends(stream: &mut reqwest::Response, within: Duration) -> bool {
    let end = async { while let Ok(Some(_)) = stream.chunk().await {} };
    tokio::time::timeout(within, end).await.is_ok()
}

#[tokio::test]
async fn the_event_stream_ends_with_its_session() {
    let plane = Plane::start(Some(TOKEN)).await;
    let (leaving, staying) = (plane.session().await, plane.session().await);
    let mut left = plane.get("/api/v1/events", Some(&leaving)).await;
    let mut kept = plane.get("/api/v1/events", Some(&staying)).await;
    first_event(&mut left).await;
    first_event(&mut kept).await;

    // "Leave" in one browser ends its stream, and only its stream.
    let request = plane.http.delete(plane.url("/api/v1/access")).header(COOKIE, &leaving);
    assert_eq!(request.send().await.expect("request").status(), StatusCode::NO_CONTENT);
    assert!(ends(&mut left, Duration::from_secs(5)).await, "the stream of a session that left");
    assert!(!ends(&mut kept, Duration::from_millis(300)).await, "another session's stream");

    // At sixty-four sessions (`staying`, `newer` and 62 more) every stream stays open; a
    // sixty-fifth session pushes the oldest out, and its stream with it, but no other.
    let newer = plane.session().await;
    let mut newer_stream = plane.get("/api/v1/events", Some(&newer)).await;
    first_event(&mut newer_stream).await;
    for _ in 0..62 {
        plane.session().await;
    }
    assert!(!ends(&mut kept, Duration::from_millis(300)).await, "sixty-four sessions are kept");
    plane.session().await;
    assert!(ends(&mut kept, Duration::from_secs(5)).await, "the stream of a pushed-out session");
    assert!(!ends(&mut newer_stream, Duration::from_millis(300)).await, "a newer session's");
}

#[tokio::test]
async fn an_open_gate_keeps_the_event_stream_open() {
    let plane = Plane::start(None).await;
    let mut stream = plane.get("/api/v1/events", None).await;
    first_event(&mut stream).await;
    let request = plane.http.delete(plane.url("/api/v1/access"));
    assert_eq!(request.send().await.expect("request").status(), StatusCode::NO_CONTENT);
    assert!(!ends(&mut stream, Duration::from_millis(300)).await);
}

#[tokio::test]
async fn the_control_plane_does_not_start_reachable_without_a_good_token() {
    let data_dir = TempDir::new().expect("temporary data directory");
    let listen: SocketAddr = "127.0.0.1:0".parse().expect("an address");

    let mut exposed = config(data_dir.path(), listen, None);
    exposed.published_address = Some("0.0.0.0".into());
    let refusal = App::new(exposed).err().expect("a refusal");
    assert!(format!("{refusal:#}").contains("0.0.0.0"), "{refusal:#}");

    // Not told where it is published, it goes by the address it listens on: a container
    // listens on every address, and a bare `docker run -p` must not open the library.
    let everywhere: SocketAddr = "0.0.0.0:0".parse().expect("an address");
    let mut untold = config(data_dir.path(), everywhere, None);
    untold.published_address = None;
    let refusal = App::new(untold).err().expect("a refusal");
    assert!(format!("{refusal:#}").contains("GLAISE_ACCESS_TOKEN"), "{refusal:#}");
    let mut local = config(data_dir.path(), listen, None);
    local.published_address = None;
    assert!(App::new(local).is_ok(), "listening on the loopback address needs no token");

    let short = config(data_dir.path(), listen, Some("fifteen-letters"));
    let refusal = App::new(short).err().expect("a refusal");
    assert!(format!("{refusal:#}").contains("16 at least"), "{refusal:#}");
}

#[tokio::test]
async fn no_answer_may_be_framed_by_another_site_or_sniffed() {
    for token in [None, Some(TOKEN)] {
        let plane = Plane::start(token).await;
        // A page, an API answer, a refusal by the gate, the health check and a job file.
        for path in ["/", "/library", "/api/v1/access", "/api/v1/system", "/healthz"] {
            let response = plane.get(path, None).await;
            let headers = response.headers();
            let header = |name: &str| headers.get(name).map(|value| value.to_str().unwrap());
            let policy = header("content-security-policy").unwrap_or_else(|| panic!("{path}"));
            assert!(policy.contains("frame-ancestors 'none'"), "{path}: {policy}");
            assert!(policy.contains("default-src 'self'"), "{path}: {policy}");
            assert_eq!(header("x-frame-options"), Some("DENY"), "{path}");
            assert_eq!(header("x-content-type-options"), Some("nosniff"), "{path}");
            assert_eq!(header("referrer-policy"), Some("same-origin"), "{path}");
        }
    }
    // A job file keeps its own policy: no scripts at all, even opened on its own.
    let plane = Plane::start(None).await;
    let file = plane.get("/api/v1/files/jobs/none/image.svg", None).await;
    let policy = file.headers().get("content-security-policy").expect("a policy");
    let policy = policy.to_str().unwrap();
    assert!(
        policy.starts_with("sandbox;") && policy.contains("frame-ancestors 'none'"),
        "{policy}"
    );
    assert_eq!(file.headers().get("x-frame-options").expect("a header"), "DENY");
}
