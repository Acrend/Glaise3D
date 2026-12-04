//! Drive a real worker over HTTP, the way the control plane will.

use std::path::Path;
use std::time::Duration;

use glaise_mock_worker::{Config, ProfileKind, serve};
use glaise_protocol::common::ErrorCode;
use glaise_protocol::common::ErrorInfo;
use glaise_protocol::worker::{Placement, WorkerJob, WorkerJobState, WorkerManifest, WorkerStatus};
use reqwest::StatusCode;
use serde_json::{Value, json};
use tempfile::TempDir;
use tokio::net::TcpListener;

/// Fast enough for tests, slow enough to poll a job while it runs (about 0.3 s per run).
const FAST: f32 = 0.05;
/// Slow enough to cancel a job or collide with it (about 3 s per run).
const SLOW: f32 = 0.5;

struct TestWorker {
    base: String,
    dir: TempDir,
    http: reqwest::Client,
}

async fn start(profile: ProfileKind, speed: f32) -> TestWorker {
    let dir = TempDir::new().expect("temporary directory");
    let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind");
    let base = format!("http://{}", listener.local_addr().expect("address"));
    let config = Config { profile, data_dir: dir.path().to_path_buf(), speed };
    tokio::spawn(serve(listener, config, std::future::pending()));
    TestWorker { base, dir, http: reqwest::Client::new() }
}

impl TestWorker {
    async fn post(&self, path: &str, body: Value) -> (StatusCode, Value) {
        let response = self
            .http
            .post(format!("{}{path}", self.base))
            .json(&body)
            .send()
            .await
            .expect("request");
        (response.status(), response.json().await.expect("json body"))
    }

    async fn status(&self) -> WorkerStatus {
        let response =
            self.http.get(format!("{}/v1/status", self.base)).send().await.expect("request");
        response.json().await.expect("status")
    }

    async fn run(&self, id: &str, task: &str, params: Value) -> (StatusCode, Value) {
        let body = json!({ "job_id": id, "task": task, "params": params, "output_dir": format!("jobs/{id}") });
        self.post("/v1/run", body).await
    }

    /// Poll until the job ends. Returns it with every progress snapshot seen on the way.
    async fn wait(&self) -> (WorkerJob, Vec<(String, f32)>) {
        let mut seen = Vec::new();
        for _ in 0..1500 {
            let job = self.status().await.job.expect("a job");
            seen.push((job.progress.stage.clone(), job.progress.fraction));
            if job.state.is_finished() {
                return (job, seen);
            }
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
        panic!("the job did not finish");
    }
}

fn image_params() -> Value {
    json!({ "prompt": "a red <fox> & friends", "width": 256, "height": 256, "seed": 3 })
}

#[tokio::test]
async fn manifests_deserialise_and_speak_protocol_one() {
    for (profile, name, task, model) in [
        (ProfileKind::Image, "image", "image.generate", "flux-3-klein"),
        (ProfileKind::Shape, "shape", "shape.generate", "trellis-2-4b"),
    ] {
        let worker = start(profile, FAST).await;
        let response =
            worker.http.get(format!("{}/v1/manifest", worker.base)).send().await.expect("request");
        let manifest: WorkerManifest = response.json().await.expect("manifest");
        assert_eq!(manifest.protocol.major, 1);
        assert_eq!(manifest.name, name);
        assert!(manifest.simulated);
        assert_eq!(manifest.tasks[0].name, task);
        assert_eq!(manifest.tasks[0].model.as_deref(), Some(model));
        assert_eq!(manifest.models[0].id, model);
    }
}

#[tokio::test]
async fn run_succeeds_writes_the_artefact_and_keeps_the_model_on_the_gpu() {
    let worker = start(ProfileKind::Image, FAST).await;
    assert_eq!(worker.status().await.model.placement, Placement::None);

    let (status, _) = worker.run("j1", "image.generate", image_params()).await;
    assert_eq!(status, StatusCode::OK);
    let (job, seen) = worker.wait().await;

    assert_eq!(job.state, WorkerJobState::Succeeded);
    assert!(seen.windows(2).all(|w| w[0].1 <= w[1].1), "fraction went down: {seen:?}");
    assert_eq!(job.progress.fraction, 1.0);
    let result = job.result.expect("a result");
    let artefact = &result.artefacts[0];
    assert_eq!(artefact.media_type, "image/svg+xml");
    assert_eq!(artefact.path, "jobs/j1/image.svg");
    let file =
        std::fs::read_to_string(worker.dir.path().join(&artefact.path)).expect("artefact file");
    assert_eq!(file.len() as u64, artefact.bytes);
    assert!(file.contains("&lt;fox&gt; &amp; friends"));
    assert_eq!(result.metadata["seed"], 3);
    assert!(result.measure.is_some());

    let status = worker.status().await;
    assert!(!status.busy);
    assert_eq!(status.model.placement, Placement::Gpu);
    let memory = status.memory.expect("memory");
    assert_eq!((memory.vram_used_mb, memory.ram_used_mb), (11_800, 40_000));
}

#[tokio::test]
async fn a_busy_worker_refuses_everything_that_would_change_its_job() {
    let worker = start(ProfileKind::Image, SLOW).await;
    assert_eq!(worker.run("j1", "image.generate", image_params()).await.0, StatusCode::OK);

    let (status, body) = worker.run("j2", "image.generate", image_params()).await;
    assert_eq!(status, StatusCode::CONFLICT);
    let error: ErrorInfo = serde_json::from_value(body).expect("ErrorInfo");
    assert_eq!(error.code, ErrorCode::Conflict);

    for (path, body) in [
        ("/v1/load", json!({ "job_id": "j3" })),
        ("/v1/park", json!({})),
        ("/v1/unload", json!({})),
    ] {
        assert_eq!(worker.post(path, body).await.0, StatusCode::CONFLICT, "{path}");
    }
    worker.post("/v1/cancel", json!({})).await;
    worker.wait().await;
}

#[tokio::test]
async fn cancel_ends_the_job_as_cancelled() {
    let worker = start(ProfileKind::Image, SLOW).await;
    worker.run("j1", "image.generate", image_params()).await;
    tokio::time::sleep(Duration::from_millis(100)).await;
    assert_eq!(worker.post("/v1/cancel", json!({})).await.0, StatusCode::OK);

    let (job, _) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Cancelled);
    assert!(job.result.is_none());
    assert!(!worker.status().await.busy);
}

#[tokio::test]
async fn simulated_failure_fails_the_job_with_the_requested_code() {
    let worker = start(ProfileKind::Image, FAST).await;
    let mut params = image_params();
    params["simulate_failure"] = json!("out_of_memory");
    worker.run("j1", "image.generate", params).await;

    let (job, _) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Failed);
    assert_eq!(job.error.expect("an error").code, ErrorCode::OutOfMemory);
}

#[tokio::test]
async fn park_and_unload_move_the_model_and_the_next_run_loads_it_again() {
    let worker = start(ProfileKind::Image, FAST).await;
    worker.run("j1", "image.generate", image_params()).await;
    worker.wait().await;

    assert_eq!(worker.post("/v1/park", json!({})).await.0, StatusCode::OK);
    let status = worker.status().await;
    assert_eq!(status.model.placement, Placement::Ram);
    let memory = status.memory.expect("memory");
    assert_eq!((memory.vram_used_mb, memory.ram_used_mb), (0, 20_000));

    assert_eq!(worker.post("/v1/unload", json!({})).await.0, StatusCode::OK);
    let status = worker.status().await;
    assert_eq!(status.model.placement, Placement::None);
    assert_eq!(status.model.id, None);

    worker.run("j2", "image.generate", image_params()).await;
    let (job, seen) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Succeeded);
    assert_eq!(seen[0].0, "loading");
    assert!(seen.iter().any(|(stage, _)| stage == "sampling"));
}

#[tokio::test]
async fn load_is_a_job_that_puts_the_model_on_the_gpu() {
    let worker = start(ProfileKind::Shape, FAST).await;
    assert_eq!(worker.post("/v1/load", json!({ "job_id": "l1" })).await.0, StatusCode::OK);
    let (job, _) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Succeeded);
    assert_eq!(worker.status().await.model.placement, Placement::Gpu);
    assert_eq!(
        worker.post("/v1/config", json!({ "vram_budget_mb": 12000 })).await.0,
        StatusCode::OK
    );
}

#[tokio::test]
async fn bad_requests_are_invalid_params() {
    let worker = start(ProfileKind::Image, FAST).await;
    for bad_dir in ["../escape", "/etc", "a/../../b", ""] {
        let body = json!({ "job_id": "j", "task": "image.generate", "params": image_params(), "output_dir": bad_dir });
        let (status, body) = worker.post("/v1/run", body).await;
        assert_eq!(status, StatusCode::BAD_REQUEST, "{bad_dir:?}");
        assert_eq!(body["code"], "invalid_params");
    }
    for (task, params) in [
        ("shape.generate", json!({ "image": "x" })),
        ("image.generate", json!({ "prompt": "" })),
        ("image.generate", json!({ "prompt": "a", "oops": 1 })),
        ("image.generate", json!({ "prompt": "a", "width": 10 })),
    ] {
        let (status, body) = worker.run("j", task, params).await;
        assert_eq!(status, StatusCode::BAD_REQUEST);
        assert_eq!(body["code"], "invalid_params");
    }
    assert!(!worker.status().await.busy);
    assert!(!Path::new(worker.dir.path()).join("escape").exists());
}

#[tokio::test]
async fn shape_run_writes_a_valid_glb() {
    let worker = start(ProfileKind::Shape, FAST).await;
    std::fs::create_dir_all(worker.dir.path().join("in")).expect("mkdir");
    std::fs::write(worker.dir.path().join("in/cat.svg"), "<svg/>").expect("input image");

    let (status, _) =
        worker.run("s1", "shape.generate", json!({ "image": "in/cat.svg", "seed": 11 })).await;
    assert_eq!(status, StatusCode::OK);
    let (job, _) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Succeeded);
    let artefact = &job.result.expect("a result").artefacts[0];
    assert_eq!(artefact.media_type, "model/gltf-binary");

    let glb = std::fs::read(worker.dir.path().join(&artefact.path)).expect("glb file");
    assert_eq!(glb.len() as u64, artefact.bytes);
    let word =
        |at: usize| u32::from_le_bytes(glb[at..at + 4].try_into().expect("4 bytes")) as usize;
    assert_eq!(&glb[0..4], b"glTF");
    assert_eq!(word(4), 2);
    assert_eq!(word(8), glb.len());

    let json_len = word(12);
    assert_eq!(json_len % 4, 0);
    assert_eq!(&glb[16..20], b"JSON");
    let document: Value = serde_json::from_slice(&glb[20..20 + json_len]).expect("JSON chunk");
    let bin_at = 20 + json_len;
    let bin_len = word(bin_at);
    assert_eq!(bin_len % 4, 0);
    assert_eq!(&glb[bin_at + 4..bin_at + 8], b"BIN\0");
    assert_eq!(bin_at + 8 + bin_len, glb.len());

    assert_eq!(document["asset"]["version"], "2.0");
    assert_eq!(document["buffers"][0]["byteLength"], bin_len);
    let position = &document["accessors"][0];
    assert_eq!(position["min"].as_array().map(Vec::len), Some(3));
    assert_eq!(position["max"].as_array().map(Vec::len), Some(3));
    assert!(document["materials"][0]["pbrMetallicRoughness"]["baseColorFactor"].is_array());
}

#[tokio::test]
async fn shape_needs_an_existing_image() {
    let worker = start(ProfileKind::Shape, FAST).await;
    let (status, body) =
        worker.run("s1", "shape.generate", json!({ "image": "in/missing.png" })).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert_eq!(body["code"], "invalid_params");
}
