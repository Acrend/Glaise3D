//! The Hugging Face token (ADR 0032), driven through the public HTTP API.
//!
//! A mock worker sits behind a small recording proxy, so that the tests can read exactly what
//! the control plane sends to `POST /v1/config`.

use std::net::SocketAddr;
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use axum::Router;
use axum::body::Bytes;
use axum::extract::State;
use axum::http::{Method, StatusCode as AxumStatus, Uri};
use axum::response::IntoResponse;
use glaise_mock_worker::{Config as WorkerConfig, ProfileKind};
use glaise_protocol::api::{ApiError, HuggingFaceSource, HuggingFaceState, SystemInfo};
use glaise_protocol::common::{ErrorCode, Secret};
use glaise_server::app::{App, serve};
use glaise_server::config::{ServeConfig, WorkerAddress};
use reqwest::StatusCode;
use reqwest::header::{COOKIE, SET_COOKIE};
use serde_json::{Value, json};
use tempfile::TempDir;
use tokio::net::TcpListener;
use tokio::sync::oneshot;

const PATIENCE: Duration = Duration::from_secs(20);
const GATE: &str = "correct-horse-battery-staple";
const TOKEN: &str = "hf_0123456789abcdefghijklmnopqrstuvwx";

/// Forwards everything to a mock worker and keeps the body of every `config` request.
#[derive(Clone)]
struct Proxy {
    target: String,
    configs: Arc<Mutex<Vec<Value>>>,
    http: reqwest::Client,
}

async fn forward(
    State(proxy): State<Proxy>,
    method: Method,
    uri: Uri,
    body: Bytes,
) -> impl IntoResponse {
    if uri.path() == "/v1/config" {
        let sent = serde_json::from_slice(&body).expect("a JSON config");
        proxy.configs.lock().unwrap().push(sent);
    }
    let url = format!("{}{}", proxy.target, uri.path());
    let method = reqwest::Method::from_bytes(method.as_str().as_bytes()).unwrap();
    let answer = proxy.http.request(method, url).body(body).send().await.expect("the worker");
    let status = AxumStatus::from_u16(answer.status().as_u16()).unwrap();
    let text = answer.bytes().await.expect("an answer");
    (status, [("content-type", "application/json")], text)
}

struct Plane {
    address: SocketAddr,
    http: reqwest::Client,
    configs: Arc<Mutex<Vec<Value>>>,
    data_dir: TempDir,
    _stop: oneshot::Sender<()>,
}

impl Plane {
    async fn start(gate: Option<&str>, environment: Option<&str>) -> Self {
        let data_dir = TempDir::new().unwrap();
        let worker = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let worker_url = format!("http://{}", worker.local_addr().unwrap());
        let config = WorkerConfig {
            profile: ProfileKind::Image,
            data_dir: data_dir.path().to_path_buf(),
            speed: 0.03,
            vram_total_mb: glaise_mock_worker::DEFAULT_VRAM_MB,
        };
        tokio::spawn(glaise_mock_worker::serve(worker, config, std::future::pending()));

        let configs = Arc::new(Mutex::new(Vec::new()));
        let proxy =
            Proxy { target: worker_url, configs: configs.clone(), http: reqwest::Client::new() };
        let front = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let front_url = format!("http://{}", front.local_addr().unwrap());
        let router = Router::new().fallback(forward).with_state(proxy);
        tokio::spawn(async move { axum::serve(front, router).await });

        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let config = ServeConfig {
            listen: address,
            data_dir: data_dir.path().to_path_buf(),
            workers: vec![WorkerAddress { name: "image".into(), url: front_url }],
            ui_dir: None,
            prototype_library: None,
            vram_budget_mb: Some(16_000),
            ram_budget_mb: Some(64_000),
            poll_ms: 20,
            worker_grace_s: 1,
            access_token: gate.map(str::to_owned),
            hugging_face_token: environment.map(Secret::new),
            published_address: Some(if gate.is_some() { "0.0.0.0" } else { "127.0.0.1" }.into()),
            allowed_hosts: Vec::new(),
        };
        let app = App::new(config).unwrap();
        let (stop, stopped) = oneshot::channel::<()>();
        tokio::spawn(serve(app, listener, async move {
            let _ = stopped.await;
        }));
        let plane = Self { address, http: reqwest::Client::new(), configs, data_dir, _stop: stop };
        plane.wait_until(|| async { !plane.configs.lock().unwrap().is_empty() }).await;
        plane
    }

    fn url(&self) -> String {
        format!("http://{}/api/v1/settings/hugging-face", self.address)
    }

    async fn wait_until<F, Fut>(&self, mut condition: F)
    where
        F: FnMut() -> Fut,
        Fut: std::future::Future<Output = bool>,
    {
        let started = Instant::now();
        while !condition().await {
            assert!(started.elapsed() < PATIENCE, "the control plane never got there");
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    }

    async fn get(&self) -> reqwest::Response {
        self.http.get(self.url()).send().await.unwrap()
    }

    async fn put(&self, body: Value) -> reqwest::Response {
        self.http.put(self.url()).json(&body).send().await.unwrap()
    }

    async fn delete(&self) -> reqwest::Response {
        self.http.delete(self.url()).send().await.unwrap()
    }

    fn last_config(&self) -> Value {
        self.configs.lock().unwrap().last().cloned().expect("a config was sent")
    }
}

async fn state(response: reqwest::Response) -> HuggingFaceState {
    assert_eq!(response.status(), StatusCode::OK);
    response.json().await.unwrap()
}

#[tokio::test]
async fn no_token_anywhere_is_reported_as_none() {
    let plane = Plane::start(None, None).await;
    assert_eq!(
        state(plane.get().await).await,
        HuggingFaceState { configured: false, source: None }
    );
    // Nothing entered: the worker is configured without a token.
    assert!(plane.last_config().get("hugging_face_token").is_none());
}

#[tokio::test]
async fn the_environment_is_the_default_and_the_interface_wins() {
    let plane = Plane::start(None, Some("hf_from_the_environment")).await;
    let env = HuggingFaceState { configured: true, source: Some(HuggingFaceSource::Environment) };
    assert_eq!(state(plane.get().await).await, env);

    let entered = state(plane.put(json!({ "token": TOKEN })).await).await;
    assert_eq!(entered.source, Some(HuggingFaceSource::Interface));
    assert_eq!(state(plane.delete().await).await, env);
    // The environment's token is the workers' own business: it is never sent to them.
    assert!(plane.last_config().get("hugging_face_token").is_none());
}

#[tokio::test]
async fn a_worker_gets_the_token_after_put_and_loses_it_after_delete() {
    let plane = Plane::start(None, None).await;
    let before = plane.configs.lock().unwrap().len();

    let saved = state(plane.put(json!({ "token": TOKEN })).await).await;
    assert_eq!(
        saved,
        HuggingFaceState { configured: true, source: Some(HuggingFaceSource::Interface) }
    );
    assert!(plane.configs.lock().unwrap().len() > before, "config sent right after the PUT");
    assert_eq!(plane.last_config()["hugging_face_token"], TOKEN);
    assert_eq!(plane.last_config()["vram_budget_mb"], 16_000, "limits travel with it");

    let forgotten = state(plane.delete().await).await;
    assert_eq!(forgotten, HuggingFaceState { configured: false, source: None });
    assert!(plane.last_config().get("hugging_face_token").is_none());
}

#[tokio::test]
async fn the_token_is_kept_in_a_private_file_outside_the_database() {
    let plane = Plane::start(None, None).await;
    plane.put(json!({ "token": TOKEN })).await;
    let file = plane.data_dir.path().join("secrets/hugging-face-token");
    assert_eq!(std::fs::read_to_string(&file).unwrap(), TOKEN);
    // Unix modes only: on Windows the file inherits the ACL of the data directory.
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        assert_eq!(std::fs::metadata(&file).unwrap().permissions().mode() & 0o777, 0o600);
    }
    let database = std::fs::read(plane.data_dir.path().join("glaise.db")).unwrap();
    assert!(!database.windows(TOKEN.len()).any(|window| window == TOKEN.as_bytes()));
}

#[tokio::test]
async fn an_empty_token_or_one_with_spaces_is_refused_and_never_repeated() {
    let plane = Plane::start(None, None).await;
    for bad in ["", "hf_with space", "hf_with\nbreak"] {
        let response = plane.put(json!({ "token": bad })).await;
        assert_eq!(response.status(), StatusCode::BAD_REQUEST);
        let text = response.text().await.unwrap();
        let error: ApiError = serde_json::from_str(&text).unwrap();
        assert_eq!(error.error.code, ErrorCode::InvalidParams);
        assert!(bad.is_empty() || !text.contains(bad), "{text}");
    }
    assert_eq!(state(plane.get().await).await.source, None);
}

#[tokio::test]
async fn the_token_never_appears_in_any_answer() {
    let plane = Plane::start(None, Some("hf_from_the_environment")).await;
    let mut bodies = vec![plane.put(json!({ "token": TOKEN })).await.text().await.unwrap()];
    bodies.push(plane.get().await.text().await.unwrap());
    for path in ["/api/v1/system", "/api/v1/openapi.json", "/api/v1/tasks"] {
        let response = plane.http.get(format!("http://{}{path}", plane.address)).send().await;
        bodies.push(response.unwrap().text().await.unwrap());
    }
    let system: SystemInfo = serde_json::from_str(&bodies[2]).unwrap();
    assert!(!system.workers.is_empty());
    bodies.push(plane.delete().await.text().await.unwrap());
    for body in bodies {
        assert!(!body.contains(TOKEN) && !body.contains("hf_from_the_environment"), "{body}");
    }
}

#[tokio::test]
async fn the_gate_protects_the_token_routes() {
    let plane = Plane::start(Some(GATE), None).await;
    assert_eq!(plane.get().await.status(), StatusCode::UNAUTHORIZED);
    assert_eq!(plane.put(json!({ "token": TOKEN })).await.status(), StatusCode::UNAUTHORIZED);
    assert_eq!(plane.delete().await.status(), StatusCode::UNAUTHORIZED);
    assert!(!plane.data_dir.path().join("secrets").exists());

    let entered = plane
        .http
        .post(format!("http://{}/api/v1/access", plane.address))
        .json(&json!({ "token": GATE }))
        .send()
        .await
        .unwrap();
    let cookie =
        entered.headers()[SET_COOKIE].to_str().unwrap().split(';').next().unwrap().to_owned();
    let with_session = plane.http.get(plane.url()).header(COOKIE, cookie).send().await.unwrap();
    assert_eq!(with_session.status(), StatusCode::OK);
}
