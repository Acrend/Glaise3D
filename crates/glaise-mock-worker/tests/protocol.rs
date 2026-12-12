//! Drive a real worker over HTTP, the way the control plane will.

use std::path::Path;
use std::time::Duration;

use glaise_mock_worker::{Config, ProfileKind, serve};
use glaise_protocol::common::ErrorInfo;
use glaise_protocol::common::{ErrorCode, Lane};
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
    let config = Config {
        profile,
        data_dir: dir.path().to_path_buf(),
        speed,
        vram_total_mb: glaise_mock_worker::DEFAULT_VRAM_MB,
    };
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
        (ProfileKind::Image, "image", "image.generate", "flux-2-klein-4b"),
        (ProfileKind::Shape, "shape", "shape.generate", "trellis-2-4b"),
    ] {
        let worker = start(profile, FAST).await;
        let response =
            worker.http.get(format!("{}/v1/manifest", worker.base)).send().await.expect("request");
        let manifest: WorkerManifest = response.json().await.expect("manifest");
        assert_eq!(manifest.protocol.major, 1);
        assert_eq!(manifest.protocol.minor, 4);
        assert_eq!(manifest.name, name);
        assert!(manifest.simulated);
        assert_eq!(manifest.tasks[0].name, task);
        assert_eq!(manifest.tasks[0].model.as_deref(), Some(model));
        assert_eq!(manifest.tasks[0].models[0], model);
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
async fn a_job_lasts_the_seconds_asked_whatever_the_speed() {
    let worker = start(ProfileKind::Image, FAST).await;
    let mut params = image_params();
    params["simulate_seconds"] = json!(1.5);
    let started = std::time::Instant::now();
    worker.run("j1", "image.generate", params).await;

    let (job, _) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Succeeded);
    // At this speed the job would otherwise be over in about 0.3 s.
    assert!(started.elapsed() >= Duration::from_millis(1400), "{:?}", started.elapsed());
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
        ("image.generate", json!({ "prompt": "a", "simulate_seconds": 0 })),
        ("image.generate", json!({ "prompt": "a", "simulate_seconds": 3600 })),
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

/// A square column of 8 vertices and 12 triangles between y = 0 and y = 2.
fn column() -> glaise_mock_worker::glb::Mesh {
    use glaise_mock_worker::glb::Mesh;
    let positions = vec![
        [-1.0, 0.0, -1.0],
        [1.0, 0.0, -1.0],
        [1.0, 0.0, 1.0],
        [-1.0, 0.0, 1.0],
        [-1.0, 2.0, -1.0],
        [1.0, 2.0, -1.0],
        [1.0, 2.0, 1.0],
        [-1.0, 2.0, 1.0],
    ];
    let normals = vec![[0.0, 1.0, 0.0]; 8];
    // Two triangles per face, wound outward.
    let indices = vec![
        0, 2, 1, 0, 3, 2, // bottom
        4, 5, 6, 4, 6, 7, // top
        0, 1, 5, 0, 5, 4, // front
        1, 2, 6, 1, 6, 5, // right
        2, 3, 7, 2, 7, 6, // back
        3, 0, 4, 3, 4, 7, // left
    ];
    Mesh { positions, normals, indices }
}

const COLOUR: [f32; 4] = [0.8, 0.2, 0.2, 1.0];

/// Write a plain model GLB into the data directory and return its relative path.
fn write_model(worker: &TestWorker, name: &str) -> String {
    let mesh = column();
    let bytes = glaise_mock_worker::glb::encode(&mesh, COLOUR);
    std::fs::write(worker.dir.path().join(name), &bytes).expect("model file");
    name.to_string()
}

/// Write a rigged GLB (the column with a skeleton) into the data directory and return its path.
fn write_rigged(worker: &TestWorker, name: &str) -> String {
    let mesh = column();
    let rig = glaise_mock_worker::rigged::rig_for(&mesh);
    let bytes = glaise_mock_worker::rigged::encode(&mesh, COLOUR, &rig, None);
    std::fs::write(worker.dir.path().join(name), &bytes).expect("rig file");
    name.to_string()
}

/// Read the JSON chunk of a GLB held in memory.
fn glb_json(glb: &[u8]) -> Value {
    let json_len = u32::from_le_bytes(glb[12..16].try_into().expect("json length")) as usize;
    serde_json::from_slice(&glb[20..20 + json_len]).expect("JSON chunk")
}

#[tokio::test]
async fn the_simulated_shape_models_carry_the_conditions_of_the_real_ones() {
    use glaise_protocol::worker::CommercialUse;
    let worker = start(ProfileKind::Shape, FAST).await;
    let response =
        worker.http.get(format!("{}/v1/manifest", worker.base)).send().await.expect("request");
    let manifest: WorkerManifest = response.json().await.expect("manifest");
    for id in ["trellis-2-4b", "pixal3d"] {
        let model = manifest.models.iter().find(|model| model.id == id).expect("shape model");
        assert_eq!(model.licence.name, "MIT, with DINOv3 under the DINOv3 License");
        assert_eq!(model.licence.commercial_use, CommercialUse::Conditional);
    }
}

#[tokio::test]
async fn rig_and_animation_manifests_deserialise_and_speak_protocol_one() {
    use glaise_protocol::worker::CommercialUse;
    for (profile, name, task, model, commercial_use) in [
        (ProfileKind::Rig, "rig", "rig.generate", "skintokens", CommercialUse::Allowed),
        (
            ProfileKind::Animation,
            "animation",
            "animation.generate",
            "unimate",
            CommercialUse::Forbidden,
        ),
    ] {
        let worker = start(profile, FAST).await;
        let response =
            worker.http.get(format!("{}/v1/manifest", worker.base)).send().await.expect("request");
        let manifest: WorkerManifest = response.json().await.expect("manifest");
        assert_eq!(manifest.protocol.major, 1);
        assert_eq!(manifest.name, name);
        assert!(manifest.simulated);
        // The animation worker also offers the clothes, without a model, on the CPU.
        let extra = if profile == ProfileKind::Animation {
            vec!["cloth.garment", "cloth.simulate"]
        } else {
            Vec::new()
        };
        let names: Vec<&str> = manifest.tasks.iter().map(|task| task.name.as_str()).collect();
        assert_eq!(names, [vec![task], extra.clone()].concat());
        for task in &manifest.tasks[1..] {
            assert_eq!((task.lane, task.model.as_deref()), (Lane::Cpu, None));
        }
        assert_eq!(manifest.tasks[0].name, task);
        assert_eq!(manifest.tasks[0].model.as_deref(), Some(model));
        assert_eq!(manifest.models[0].id, model);
        assert_eq!(manifest.models[0].licence.commercial_use, commercial_use);
    }
}

#[tokio::test]
async fn rig_run_writes_glb_with_skin_and_fbx() {
    let worker = start(ProfileKind::Rig, FAST).await;
    let model_path = write_model(&worker, "column.glb");

    let (status, _) = worker
        .run("r1", "rig.generate", json!({ "model": model_path, "tries": 2, "seed": 42 }))
        .await;
    assert_eq!(status, StatusCode::OK);
    let (job, _) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Succeeded);

    let result = job.result.expect("a result");
    assert_eq!(result.artefacts.len(), 2);

    // First artefact: rig.glb
    let glb_art = &result.artefacts[0];
    assert_eq!(glb_art.role, "rig");
    assert_eq!(glb_art.media_type, "model/gltf-binary");
    let glb_bytes = std::fs::read(worker.dir.path().join(&glb_art.path)).expect("rig.glb");
    assert_eq!(glb_bytes.len() as u64, glb_art.bytes);

    // Second artefact: rig.fbx
    let fbx_art = &result.artefacts[1];
    assert_eq!(fbx_art.role, "fbx");
    assert_eq!(fbx_art.media_type, "application/octet-stream");
    let fbx_bytes = std::fs::read(worker.dir.path().join(&fbx_art.path)).expect("rig.fbx");
    assert_eq!(fbx_bytes.len() as u64, fbx_art.bytes);

    // The rig holds the mesh of the model, untouched.
    let (mesh, colour) = glaise_mock_worker::rigged::decode(&glb_bytes).expect("a readable GLB");
    let model = column();
    assert_eq!(mesh.positions, model.positions);
    assert_eq!(mesh.normals, model.normals);
    assert_eq!(mesh.indices, model.indices);
    assert_eq!(colour, COLOUR);
    let doc = glb_json(&glb_bytes);

    // One skin with BONE_COUNT joints, no animation key.
    let skins = doc["skins"].as_array().expect("skins array");
    assert_eq!(skins.len(), 1);
    let joints = skins[0]["joints"].as_array().expect("joints");
    assert_eq!(joints.len(), glaise_mock_worker::rigged::BONE_COUNT);
    assert!(doc.get("animations").is_none(), "no animations on a rig");

    // Metadata.
    let meta = &result.metadata;
    assert_eq!(meta["bone_count"], glaise_mock_worker::rigged::BONE_COUNT);
    assert_eq!(meta["tries"], 2);
    assert_eq!(meta["seed"], 42);
    assert_eq!(meta["source_model"], model_path);
}

#[tokio::test]
async fn rig_fbx_starts_with_fbx_header() {
    let worker = start(ProfileKind::Rig, FAST).await;
    let model_path = write_model(&worker, "col.glb");

    worker.run("r1", "rig.generate", json!({ "model": model_path })).await;
    let (job, _) = worker.wait().await;
    let result = job.result.expect("a result");
    let fbx_path = worker.dir.path().join(&result.artefacts[1].path);
    let text = std::fs::read_to_string(fbx_path).expect("fbx file");
    assert!(text.starts_with("; FBX 7.4.0 project file"), "unexpected FBX header");
}

#[tokio::test]
async fn bad_rig_params_are_refused() {
    let worker = start(ProfileKind::Rig, FAST).await;
    let model_path = write_model(&worker, "m.glb");

    for (label, params) in [
        ("tries 0", json!({ "model": model_path, "tries": 0 })),
        ("tries 4", json!({ "model": model_path, "tries": 4 })),
        ("missing model file", json!({ "model": "no/such/file.glb" })),
        ("path with ..", json!({ "model": "../escape.glb" })),
        ("unknown param", json!({ "model": model_path, "oops": 1 })),
        ("no model", json!({ "tries": 1 })),
    ] {
        let (status, body) = worker.run("j", "rig.generate", params).await;
        assert_eq!(status, StatusCode::BAD_REQUEST, "{label}");
        let error: ErrorInfo = serde_json::from_value(body).expect("ErrorInfo");
        assert_eq!(error.code, ErrorCode::InvalidParams, "{label}");
    }
    assert!(!worker.status().await.busy);
}

#[tokio::test]
async fn animation_needs_download_before_it_succeeds() {
    let worker = start(ProfileKind::Animation, FAST).await;
    let rig_path = write_rigged(&worker, "rigged.glb");

    // First run without download: accepted (HTTP 200) but the job fails with ModelMissing.
    let (status, _) = worker
        .run("a1", "animation.generate", json!({ "rig": rig_path, "prompt": "walk forward" }))
        .await;
    assert_eq!(status, StatusCode::OK);
    let (job, _) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Failed);
    assert_eq!(job.error.expect("an error").code, ErrorCode::ModelMissing);
    assert!(job.result.is_none());
    // Model stays unloaded.
    assert_eq!(worker.status().await.model.placement, Placement::None);

    // Second run with download: succeeds.
    let (status, _) = worker
        .run(
            "a2",
            "animation.generate",
            json!({ "rig": rig_path, "prompt": "walk forward", "download": true }),
        )
        .await;
    assert_eq!(status, StatusCode::OK);
    let (job, _) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Succeeded);
    let result = job.result.expect("a result");
    assert_eq!(result.artefacts.len(), 2);
    assert_eq!(result.artefacts[0].role, "animation");
    assert_eq!(result.artefacts[0].media_type, "model/gltf-binary");
    assert_eq!(result.artefacts[1].role, "fbx");
    assert_eq!(result.artefacts[1].media_type, "application/octet-stream");

    // The GLB has exactly one animation entry with BONE_COUNT channels.
    let glb_bytes =
        std::fs::read(worker.dir.path().join(&result.artefacts[0].path)).expect("animation.glb");
    let doc = glb_json(&glb_bytes);
    let anims = doc["animations"].as_array().expect("animations");
    assert_eq!(anims.len(), 1);
    let channels = anims[0]["channels"].as_array().expect("channels");
    assert_eq!(channels.len(), glaise_mock_worker::rigged::BONE_COUNT);

    // Metadata.
    let meta = &result.metadata;
    assert_eq!(meta["duration_s"], 2.0);
    assert_eq!(meta["bone_count"], glaise_mock_worker::rigged::BONE_COUNT);
    assert_eq!(meta["loop"], false);
    assert_eq!(meta["source_rig"], rig_path);

    // Third run without download now succeeds because the model was downloaded.
    let (status, _) = worker
        .run("a3", "animation.generate", json!({ "rig": rig_path, "prompt": "wave hello" }))
        .await;
    assert_eq!(status, StatusCode::OK);
    let (job, _) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Succeeded);
    // Files are there.
    let r = job.result.expect("a result");
    assert!(worker.dir.path().join(&r.artefacts[0].path).exists());
    assert!(worker.dir.path().join(&r.artefacts[1].path).exists());
}

#[tokio::test]
async fn bad_animation_params_are_refused() {
    let worker = start(ProfileKind::Animation, FAST).await;
    let rig_path = write_rigged(&worker, "r.glb");

    for (label, params) in [
        ("empty prompt", json!({ "rig": rig_path, "prompt": "" })),
        ("spaces only", json!({ "rig": rig_path, "prompt": "   " })),
        ("501 chars", json!({ "rig": rig_path, "prompt": "x".repeat(501) })),
        ("tries 5", json!({ "rig": rig_path, "prompt": "go", "tries": 5 })),
        ("missing rig", json!({ "rig": "no/rig.glb", "prompt": "go" })),
    ] {
        let (status, body) = worker.run("j", "animation.generate", params).await;
        assert_eq!(status, StatusCode::BAD_REQUEST, "{label}");
        let error: ErrorInfo = serde_json::from_value(body).expect("ErrorInfo");
        assert_eq!(error.code, ErrorCode::InvalidParams, "{label}");
    }
    assert!(!worker.status().await.busy);
}

#[tokio::test]
async fn rig_run_can_be_cancelled() {
    let worker = start(ProfileKind::Rig, SLOW).await;
    let model_path = write_model(&worker, "slow_col.glb");

    worker.run("r1", "rig.generate", json!({ "model": model_path })).await;
    tokio::time::sleep(Duration::from_millis(100)).await;
    assert_eq!(worker.post("/v1/cancel", json!({})).await.0, StatusCode::OK);

    let (job, _) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Cancelled);
    assert!(job.result.is_none());
    assert!(!worker.status().await.busy);
}

#[tokio::test]
async fn a_request_a_web_page_could_send_is_refused() {
    let worker = start(ProfileKind::Image, FAST).await;
    let url = |path: &str| format!("{}{path}", worker.base);
    let code = |response: reqwest::Response| async move {
        let status = response.status();
        let error: ErrorInfo = response.json().await.expect("ErrorInfo");
        (status, error.code)
    };

    // What a page of any site may send without a preflight: a typed body, or one with no type.
    let token = r#"{"hugging_face_token": "hf_from_a_web_page"}"#;
    for content_type in
        [Some("text/plain;charset=UTF-8"), Some("application/x-www-form-urlencoded"), None]
    {
        let mut request = worker.http.post(url("/v1/config")).body(token);
        if let Some(content_type) = content_type {
            request = request.header("content-type", content_type);
        }
        let answer = code(request.send().await.expect("request")).await;
        assert_eq!(
            answer,
            (StatusCode::UNSUPPORTED_MEDIA_TYPE, ErrorCode::InvalidParams),
            "{content_type:?}"
        );
    }
    let typed = worker.http.post(url("/v1/cancel")).header("content-type", "text/plain");
    let answer = code(typed.send().await.expect("request")).await;
    assert_eq!(answer, (StatusCode::UNSUPPORTED_MEDIA_TYPE, ErrorCode::InvalidParams));

    // A browser adds Origin to every write a page sends to another site, even without a body.
    let run = json!({ "job_id": "j", "task": "image.generate", "params": { "prompt": "a fox" },
                      "output_dir": "jobs/j" });
    for request in [
        worker.http.post(url("/v1/cancel")),
        worker.http.post(url("/v1/run")).json(&run),
        worker.http.get(url("/v1/status")),
    ] {
        let request = request.header("origin", "http://evil.example");
        let answer = code(request.send().await.expect("request")).await;
        assert_eq!(answer, (StatusCode::FORBIDDEN, ErrorCode::Forbidden));
    }
    assert!(worker.status().await.job.is_none(), "nothing was run");
    // The very same run, sent by the control plane, is accepted.
    assert_eq!(worker.post("/v1/run", run).await.0, StatusCode::OK);

    // The control plane's own requests: cancel, park and unload carry no body and no type.
    let cancel = worker.http.post(url("/v1/cancel")).send().await.expect("request");
    assert_eq!(cancel.status(), StatusCode::OK);
}

#[tokio::test]
async fn a_garment_is_cut_then_simulated_on_a_clip() {
    let worker = start(ProfileKind::Animation, FAST).await;
    let rig = write_rigged(&worker, "rig.glb");
    let look = write_model(&worker, "skirt.glb");
    let params = json!({ "look": look, "rig": rig, "slot": "lower", "pleats": 8 });
    let (status, _) = worker.run("g1", "cloth.garment", params).await;
    assert_eq!(status, StatusCode::OK);
    let (job, _) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Succeeded);
    let result = job.result.expect("a result");
    let roles: Vec<&str> = result.artefacts.iter().map(|a| a.role.as_str()).collect();
    assert_eq!(roles, ["model", "garment", "texture"]);
    assert_eq!(result.metadata["settings"]["pleats"], 8);
    let preview_bytes =
        std::fs::read(worker.dir.path().join(&result.artefacts[0].path)).expect("dressed preview");
    let preview = glb_json(&preview_bytes);
    assert_eq!(preview["nodes"][1]["name"], "Garment_lower");
    assert_eq!(preview["nodes"][1]["mesh"], 1);
    let garment = result.artefacts[1].path.clone();

    let params = json!({ "animation": rig, "garments": [garment] });
    let (status, _) = worker.run("s1", "cloth.simulate", params).await;
    assert_eq!(status, StatusCode::OK);
    let (job, _) = worker.wait().await;
    assert_eq!(job.state, WorkerJobState::Succeeded);
    let result = job.result.expect("a result");
    assert_eq!(result.artefacts[0].role, "animation");
    let bytes = std::fs::read(worker.dir.path().join(&result.artefacts[0].path)).expect("clip");
    assert!(glb_json(&bytes).get("animations").is_some(), "the dressed clip moves");

    let design = json!({"version": 1, "base": "pants"}).to_string();
    let preview = json!({"look": "", "rig": rig, "slot": "upper", "pattern": design});
    assert_eq!(worker.run("preview", "cloth.garment", preview).await.0, StatusCode::OK);
    let (preview, _) = worker.wait().await;
    assert_eq!(preview.state, WorkerJobState::Succeeded);

    // A garment must be a file `cloth.garment` wrote, and a slot one of the four.
    let (status, _) =
        worker.run("s2", "cloth.simulate", json!({ "animation": rig, "garments": [look] })).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    let params = json!({ "look": look, "rig": rig, "slot": "feet" });
    let (status, _) = worker.run("g2", "cloth.garment", params).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
}
