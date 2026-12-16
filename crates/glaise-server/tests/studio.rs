//! The control plane and two real mock workers, driven through the public HTTP API.
//!
//! Nothing here is faked on the control plane's side: it starts as it does in production, with a
//! database in a temporary data directory and workers reached over HTTP. Only the models are
//! simulated, by the mock worker. Tests wait by polling, never by sleeping a fixed time.

use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{Duration, Instant};

use glaise_mock_worker::{Config as WorkerConfig, ProfileKind};
use glaise_protocol::api::{
    ApiError, BudgetOrigin, Creation, CreationList, Deleted, Event, Job, JobList, JobState, Mode,
    Step, StepFile, SystemInfo, TaskList, WorkerInfo,
};
use glaise_protocol::common::{ErrorCode, MemoryNeed};
use glaise_protocol::review::{REVIEW_KEY, Review};
use glaise_protocol::worker::{
    FilesState, Placement, WorkerJob, WorkerJobKind, WorkerJobState, WorkerStatus,
};
use glaise_server::app::{App, serve};
use glaise_server::config::{ServeConfig, WorkerAddress};
use reqwest::StatusCode;
use serde::de::DeserializeOwned;
use serde_json::{Value, json};
use tempfile::TempDir;
use tokio::net::TcpListener;
use tokio::sync::oneshot;
use tokio::task::JoinHandle;

/// A run takes about 0.3 s (0.7 s for the whole chain) with a cold model.
const FAST: f32 = 0.03;
/// Slow enough to cancel, queue behind, or stop the control plane during a job: about 1.6 s cold.
const SLOW: f32 = 0.15;
/// Explicit test limits keep unrelated job tests independent of the host memory.
const TEST_BUDGET: Option<(u32, u32)> = Some((16_000, 64_000));
/// A test that waits longer than this has hung: fail with what was last seen. Generous because the
/// tests run side by side: on the Windows runner of CI the five jobs of the chain once took more
/// than 30 s while still moving.
const PATIENCE: Duration = Duration::from_secs(60);

/// One control plane, running until [`Plane::stop`].
struct Plane {
    base: String,
    app: std::sync::Arc<App>,
    stop: oneshot::Sender<()>,
    task: JoinHandle<anyhow::Result<()>>,
}

/// The mock workers and, usually, a control plane in front of them.
struct Studio {
    image_url: String,
    shape_url: String,
    judge_url: String,
    rig_url: String,
    animation_url: String,
    assembly_url: String,
    data_dir: TempDir,
    http: reqwest::Client,
    plane: Option<Plane>,
}

async fn start_worker(profile: ProfileKind, data_dir: &TempDir, speed: f32) -> String {
    let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind a worker");
    let url = format!("http://{}", listener.local_addr().expect("worker address"));
    let config = WorkerConfig {
        profile,
        data_dir: data_dir.path().to_path_buf(),
        speed,
        vram_total_mb: glaise_mock_worker::DEFAULT_VRAM_MB,
    };
    tokio::spawn(glaise_mock_worker::serve(listener, config, std::future::pending()));
    url
}

impl Studio {
    /// Workers and control plane, ready to take jobs.
    async fn start(speed: f32, budget: Option<(u32, u32)>) -> Self {
        let data_dir = TempDir::new().expect("temporary data directory");
        let image_url = start_worker(ProfileKind::Image, &data_dir, speed).await;
        let shape_url = start_worker(ProfileKind::Shape, &data_dir, speed).await;
        let judge_url = start_worker(ProfileKind::Judge, &data_dir, speed).await;
        let rig_url = start_worker(ProfileKind::Rig, &data_dir, speed).await;
        let animation_url = start_worker(ProfileKind::Animation, &data_dir, speed).await;
        let assembly_url = start_worker(ProfileKind::Assembly, &data_dir, speed).await;
        let http = reqwest::Client::new();
        let plane = None;
        let mut studio = Self {
            image_url,
            shape_url,
            judge_url,
            rig_url,
            animation_url,
            assembly_url,
            data_dir,
            http,
            plane,
        };
        studio.start_plane(budget).await;
        studio
    }

    /// Starts a control plane on the data directory and the workers, and waits until it has
    /// reached every worker (it refuses jobs for tasks it has not heard of yet).
    async fn start_plane(&mut self, budget: Option<(u32, u32)>) {
        let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind the control plane");
        let address = listener.local_addr().expect("control plane address");
        let worker = |name: &str, url: &str| WorkerAddress { name: name.into(), url: url.into() };
        let config = ServeConfig {
            listen: address,
            data_dir: self.data_dir.path().to_path_buf(),
            workers: vec![
                worker("image", &self.image_url),
                worker("shape", &self.shape_url),
                worker("judge", &self.judge_url),
                worker("rig", &self.rig_url),
                worker("animation", &self.animation_url),
                worker("assembly", &self.assembly_url),
            ],
            ui_dir: None,
            prototype_library: None,
            vram_budget_mb: budget.map(|(vram, _)| vram),
            ram_budget_mb: budget.map(|(_, ram)| ram),
            poll_ms: 20,
            worker_grace_s: 1,
            access_token: None,
            published_address: None,
            allowed_hosts: Vec::new(),
            hugging_face_token: None,
        };
        let app = App::new(config).expect("start the control plane");
        let (stop, stopped) = oneshot::channel();
        let task = tokio::spawn(serve(app.clone(), listener, async move {
            let _ = stopped.await;
        }));
        self.plane = Some(Plane { base: format!("http://{address}"), app, stop, task });

        let started = Instant::now();
        loop {
            let system = self.system().await;
            if system.workers.len() == 6 && system.workers.iter().all(|worker| worker.reachable) {
                return;
            }
            assert!(started.elapsed() < PATIENCE, "the workers were never reached: {system:?}");
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    }

    /// Shuts the control plane down gracefully and waits until it is gone.
    async fn stop_plane(&mut self) {
        let plane = self.plane.take().expect("a running control plane");
        plane.stop.send(()).expect("the control plane is still listening for its shutdown");
        plane.task.await.expect("the server task").expect("a clean shutdown");
    }

    fn url(&self, path: &str) -> String {
        let plane = self.plane.as_ref().expect("a running control plane");
        format!("{}{path}", plane.base)
    }

    async fn get(&self, path: &str) -> reqwest::Response {
        self.http.get(self.url(path)).send().await.expect("request")
    }

    async fn get_json<T: DeserializeOwned>(&self, path: &str) -> T {
        let response = self.get(path).await;
        assert_eq!(response.status(), StatusCode::OK, "GET {path}");
        response.json().await.expect("a JSON body")
    }

    async fn system(&self) -> SystemInfo {
        self.get_json("/api/v1/system").await
    }

    async fn choose_budget(&self, budget: Option<MemoryNeed>) -> SystemInfo {
        self.http
            .put(self.url("/api/v1/system/budget"))
            .json(&json!({ "budget": budget }))
            .send()
            .await
            .expect("request")
            .error_for_status()
            .expect("budget accepted")
            .json()
            .await
            .expect("system info")
    }

    async fn manage(&self, method: reqwest::Method, path: &str) -> (StatusCode, Value) {
        let response = self.http.request(method, self.url(path)).send().await.expect("request");
        (response.status(), response.json().await.expect("a JSON body"))
    }

    /// The names of the tasks one worker offers, as `GET /tasks` lists them.
    async fn tasks_of(&self, worker: &str) -> Vec<String> {
        let listed: Value = self.get_json("/api/v1/tasks").await;
        let tasks = listed["tasks"].as_array().expect("a list of tasks");
        let of_worker = tasks.iter().filter(|task| task["worker"] == worker);
        of_worker.map(|task| task["task"]["name"].as_str().expect("a name").to_string()).collect()
    }

    /// Creates a job and returns it as the API answers: `queued`.
    async fn create(&self, task: &str, params: Value) -> Job {
        let (status, body) = self.try_create(task, params).await;
        assert_eq!(status, StatusCode::CREATED, "creating {task}: {body}");
        serde_json::from_value(body).expect("a job")
    }

    async fn try_create(&self, task: &str, params: Value) -> (StatusCode, Value) {
        let response = self
            .http
            .post(self.url("/api/v1/jobs"))
            .json(&json!({ "task": task, "params": params }))
            .send()
            .await
            .expect("request");
        (response.status(), response.json().await.expect("a JSON body"))
    }

    /// Sends a file as an imported picture and returns the answer as it came.
    async fn import(&self, bytes: Vec<u8>, name: &str) -> (StatusCode, Value) {
        let url = self.url("/api/v1/imports/image");
        let url = reqwest::Url::parse_with_params(&url, [("name", name)]).expect("a URL");
        let response = self.http.post(url).body(bytes).send().await.expect("request");
        (response.status(), response.json().await.expect("a JSON body"))
    }

    /// The event stream, subscribed: nothing that happens after this call is missed.
    async fn events(&self) -> EventStream {
        let response = self.get("/api/v1/events").await;
        assert_eq!(response.status(), StatusCode::OK);
        EventStream { response, buffer: String::new() }
    }

    async fn delete(&self, id: &str) -> (StatusCode, Value) {
        let response = self.http.delete(self.url(&format!("/api/v1/jobs/{id}"))).send().await;
        let response = response.expect("request");
        (response.status(), response.json().await.expect("a JSON body"))
    }

    async fn creations(&self, query: &str) -> Vec<Creation> {
        self.get_json::<CreationList>(&format!("/api/v1/creations{query}")).await.creations
    }

    /// An image, a 3D model of it, and that model exported again.
    async fn run_line(&self) -> [Job; 3] {
        let (image, shape) = self.run_chain().await;
        let artefacts = &shape.result.as_ref().expect("a result").artefacts;
        let latent = artefacts.iter().find(|a| a.role == "latent").expect("a latent artefact");
        let export = self.create("shape.export", json!({ "latent": latent.path })).await;
        let export = self.wait_for_state(&export.id, JobState::Succeeded).await;
        [image, shape, export]
    }

    async fn cancel(&self, id: &str) -> (StatusCode, Value) {
        let response = self.http.post(self.url(&format!("/api/v1/jobs/{id}/cancel"))).send().await;
        let response = response.expect("request");
        (response.status(), response.json().await.expect("a JSON body"))
    }

    async fn job(&self, id: &str) -> Job {
        self.get_json(&format!("/api/v1/jobs/{id}")).await
    }

    async fn jobs(&self) -> Vec<Job> {
        self.get_json::<JobList>("/api/v1/jobs").await.jobs
    }

    /// Polls until `done` accepts the job. Panics with the last job seen when it never does.
    async fn wait_for(&self, id: &str, what: &str, done: impl Fn(&Job) -> bool) -> Job {
        let started = Instant::now();
        loop {
            let job = self.job(id).await;
            if done(&job) {
                return job;
            }
            assert!(
                started.elapsed() < PATIENCE,
                "timed out waiting for the job to be {what}; last seen: {job:#?}"
            );
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    }

    async fn wait_for_end(&self, id: &str) -> Job {
        self.wait_for(id, "final", |job| job.state.is_final()).await
    }

    async fn wait_for_state(&self, id: &str, state: JobState) -> Job {
        self.wait_for(id, &format!("{state:?}"), |job| job.state == state).await
    }

    /// An image job that ends, then the shape job fed with its picture.
    async fn run_chain(&self) -> (Job, Job) {
        let image = self.create("image.generate", image_params()).await;
        let image = self.wait_for_state(&image.id, JobState::Succeeded).await;
        let shape = self.create("shape.generate", json!({ "image": artefact_path(&image) })).await;
        let shape = self.wait_for_state(&shape.id, JobState::Succeeded).await;
        (image, shape)
    }
}

fn image_params() -> Value {
    json!({ "prompt": "a small blue teapot", "width": 256, "height": 256, "seed": 1 })
}

fn artefact_path(job: &Job) -> String {
    let result = job.result.as_ref().expect("a result");
    result.artefacts[0].path.clone()
}

fn placement_of(system: &SystemInfo, worker: &str) -> Placement {
    let worker = system.workers.iter().find(|info| info.name == worker).expect("a known worker");
    worker.status.as_ref().expect("a reachable worker").model.placement
}

async fn worker_status(http: &reqwest::Client, url: &str) -> WorkerStatus {
    let response = http.get(format!("{url}/v1/status")).send().await.expect("request");
    response.json().await.expect("a worker status")
}

fn error_of(job: &Job) -> (ErrorCode, String) {
    let error = job.error.as_ref().unwrap_or_else(|| panic!("the job has no error: {job:#?}"));
    (error.code, error.message.clone())
}

#[tokio::test]
async fn the_system_reports_demo_mode_with_its_workers_and_their_tasks() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    let system = studio.system().await;
    assert_eq!(system.mode, Mode::Demo);
    let expected = [
        ("image", "image.generate"),
        ("shape", "shape.generate"),
        ("judge", "image.review"),
        ("rig", "rig.generate"),
        ("animation", "animation.generate"),
        ("assembly", "assembly.place"),
    ];
    assert_eq!(system.workers.len(), expected.len());
    for (info, name, task) in
        system.workers.iter().zip(expected).map(|(info, (name, task))| (info, name, task))
    {
        assert_eq!(info.name, name);
        assert!(info.reachable, "{name} should be reachable");
        let manifest = info.manifest.as_ref().expect("a manifest");
        assert_eq!(manifest.name, name);
        assert!(manifest.simulated);
        assert_eq!(manifest.tasks[0].name, task);
        assert!(info.status.is_some());
    }

    let tasks: TaskList = studio.get_json("/api/v1/tasks").await;
    let mut offered: Vec<(&str, &str)> =
        tasks.tasks.iter().map(|info| (info.worker.as_str(), info.task.name.as_str())).collect();
    offered.sort_unstable();
    assert_eq!(
        offered,
        [
            ("animation", "animation.generate"),
            ("animation", "cloth.garment"),
            ("animation", "cloth.simulate"),
            ("assembly", "assembly.merge"),
            ("assembly", "assembly.place"),
            ("image", "image.character"),
            ("image", "image.edit"),
            ("image", "image.generate"),
            ("image", "image.head"),
            ("image", "image.piece"),
            ("image", "image.topology"),
            ("image", "image.view"),
            ("judge", "image.review"),
            ("judge", "model.review"),
            ("rig", "rig.generate"),
            ("shape", "shape.export"),
            ("shape", "shape.generate"),
            ("shape", "shape.head_cut"),
            ("shape", "shape.head_project"),
            ("shape", "shape.project"),
            ("shape", "shape.repaint"),
            ("shape", "shape.topology_build"),
            ("shape", "shape.topology_prepare")
        ]
    );
}

#[tokio::test]
async fn an_image_job_goes_from_queued_to_succeeded_and_its_file_can_be_downloaded() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    let created = studio.create("image.generate", image_params()).await;
    assert_eq!(created.state, JobState::Queued);
    assert_eq!(created.worker, "image");

    let running = studio.wait_for_state(&created.id, JobState::Running).await;
    assert!(running.started_at.is_some());
    assert!(running.ended_at.is_none());

    let done = studio.wait_for_state(&created.id, JobState::Succeeded).await;
    let (started, ended) = (done.started_at.expect("started_at"), done.ended_at.expect("ended_at"));
    assert!(started <= ended);
    assert!(done.progress.is_none(), "a finished job has no progress");
    assert!(done.error.is_none());
    let result = done.result.as_ref().expect("a result");
    assert_eq!(result.artefacts.len(), 1);
    let artefact = &result.artefacts[0];
    assert_eq!(artefact.media_type, "image/svg+xml");

    let response = studio.get(&format!("/api/v1/files/{}", artefact.path)).await;
    assert_eq!(response.status(), StatusCode::OK);
    let policy = response.headers().get("content-security-policy").expect("a content policy");
    let policy = policy.to_str().unwrap();
    assert!(policy.contains("sandbox") && policy.contains("frame-ancestors 'none'"), "{policy}");
    assert_eq!(response.headers().get("x-frame-options").expect("a frame rule"), "DENY");
    let body = response.bytes().await.expect("a body");
    assert_eq!(body.len() as u64, artefact.bytes);
    assert!(body.starts_with(b"<svg"), "not an SVG: {:?}", &body[..body.len().min(40)]);
}

#[tokio::test]
async fn a_shape_job_fed_with_the_image_artefact_produces_a_glb() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    let (image, shape) = studio.run_chain().await;
    assert_eq!(shape.worker, "shape");
    let artefact = &shape.result.as_ref().expect("a result").artefacts[0];
    assert_eq!(artefact.media_type, "model/gltf-binary");
    assert!(artefact.path.starts_with("jobs/"), "path: {}", artefact.path);
    assert_ne!(artefact.path, artefact_path(&image));

    let response = studio.get(&format!("/api/v1/files/{}", artefact.path)).await;
    assert_eq!(response.status(), StatusCode::OK);
    let body = response.bytes().await.expect("a body");
    assert!(body.starts_with(b"glTF"), "not a GLB: {:?}", &body[..body.len().min(8)]);
}

#[tokio::test]
async fn a_model_is_exported_again_from_the_latent_its_generation_kept() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let (_, shape) = studio.run_chain().await;
    let artefacts = &shape.result.as_ref().expect("a result").artefacts;
    let latent = artefacts.iter().find(|a| a.role == "latent").expect("a latent artefact");

    let params = json!({ "latent": latent.path, "preset": "game" });
    let export = studio.create("shape.export", params).await;
    let export = studio.wait_for_state(&export.id, JobState::Succeeded).await;

    let result = export.result.expect("a result");
    assert_eq!(result.artefacts[0].role, "model");
    assert_eq!(result.metadata["preset"], "game");
    assert_eq!(result.metadata["source_latent"], latent.path.as_str());
    // The same seed gives the same vase: the export is the generation's model again.
    let first = shape.result.as_ref().expect("a result");
    assert_eq!(result.metadata["face_count"], first.metadata["face_count"]);
}

#[tokio::test]
async fn with_a_budget_the_idle_model_is_parked_in_ram_to_make_room() {
    let studio = Studio::start(FAST, Some((16_000, 64_000))).await;

    studio.run_chain().await;

    let system = studio.system().await;
    assert_eq!(placement_of(&system, "image"), Placement::Ram);
    assert_eq!(placement_of(&system, "shape"), Placement::Gpu);
}

#[tokio::test]
async fn with_enough_memory_both_models_stay_on_the_gpu() {
    let studio = Studio::start(FAST, Some((32_000, 80_000))).await;

    studio.run_chain().await;

    let system = studio.system().await;
    assert_eq!(placement_of(&system, "image"), Placement::Gpu);
    assert_eq!(placement_of(&system, "shape"), Placement::Gpu);
}

#[tokio::test]
async fn a_job_whose_model_exceeds_the_budget_fails_with_out_of_memory() {
    let studio = Studio::start(FAST, Some((8_000, 64_000))).await;

    let job = studio.create("image.generate", image_params()).await;
    let failed = studio.wait_for_state(&job.id, JobState::Failed).await;

    let (code, message) = error_of(&failed);
    assert_eq!(code, ErrorCode::OutOfMemory);
    assert!(message.contains("budget"), "the message should mention the budget: {message}");
    assert!(failed.result.is_none());
}

#[tokio::test]
async fn a_job_is_planned_with_what_its_parameters_need() {
    let studio = Studio::start(FAST, Some((12_000, 64_000))).await;
    let mut params = image_params();
    params["model"] = json!("flux-2-klein-4b-nf4");
    let image = studio.create("image.generate", params).await;
    let image = studio.wait_for_state(&image.id, JobState::Succeeded).await;
    let shape =
        |resolution: u32| json!({ "image": artefact_path(&image), "resolution": resolution });

    // The model needs 11400 MB, but 15500 MB on a 1536 grid: more than the budget, so that job
    // fails at once instead of starting.
    let large = studio.create("shape.generate", shape(1536)).await;
    let failed = studio.wait_for_state(&large.id, JobState::Failed).await;
    let (code, message) = error_of(&failed);
    assert_eq!(code, ErrorCode::OutOfMemory);
    assert!(message.contains("15500 MB of VRAM"), "the job's own need: {message}");
    let status = worker_status(&studio.http, &studio.shape_url).await;
    assert!(status.job.is_none(), "the worker was given the job: {:?}", status.job);

    // A grid the task does not offer is the worker's to refuse, not a lack of memory.
    let invalid = studio.create("shape.generate", shape(2048)).await;
    let failed = studio.wait_for_state(&invalid.id, JobState::Failed).await;
    assert_eq!(error_of(&failed).0, ErrorCode::InvalidParams);

    let small = studio.create("shape.generate", shape(1024)).await;
    studio.wait_for_state(&small.id, JobState::Succeeded).await;
}

#[tokio::test]
async fn a_job_runs_with_the_chosen_model_and_its_memory_budget() {
    let studio = Studio::start(FAST, Some((8_000, 64_000))).await;
    let model = "flux-2-klein-4b-nf4";
    let mut params = image_params();
    params["model"] = json!(model);
    let job = studio.create("image.generate", params).await;
    let done = studio.wait_for_state(&job.id, JobState::Succeeded).await;
    assert_eq!(done.params["model"], model);
    let status = worker_status(&studio.http, &studio.image_url).await;
    assert_eq!(status.model.id.as_deref(), Some(model));
    assert_eq!(status.model.placement, Placement::Gpu);
    let reported = status.job.unwrap();
    assert_eq!(reported.id, job.id);
    assert_eq!(reported.model.as_deref(), Some(model));
}

#[tokio::test]
async fn an_unknown_model_choice_is_refused_when_the_job_is_created() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let mut params = image_params();
    params["model"] = json!("unknown");
    let (status, error) = studio.try_create("image.generate", params).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    assert_eq!(error["error"]["code"], "invalid_params");
    let message = error["error"]["message"].as_str().unwrap();
    for model in ["flux-2-klein-4b", "flux-2-klein-4b-nf4", "flux-3-klein", "qwen-image-2.1-turbo"]
    {
        assert!(message.contains(model), "{message}");
    }
    assert!(studio.jobs().await.is_empty());
}

#[tokio::test]
async fn choosing_a_second_model_replaces_the_first_on_the_same_worker() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    for model in ["flux-2-klein-4b", "flux-2-klein-4b-nf4"] {
        let mut params = image_params();
        params["model"] = json!(model);
        let job = studio.create("image.generate", params).await;
        let done = studio.wait_for_state(&job.id, JobState::Succeeded).await;
        let status = worker_status(&studio.http, &studio.image_url).await;
        assert_eq!(status.model.id.as_deref(), Some(model));
        assert_eq!(status.model.placement, Placement::Gpu);
        assert_eq!(
            status.memory.unwrap().vram_used_mb,
            done.result.unwrap().measure.unwrap().vram_peak_mb
        );
    }

    // The replaced model can be deleted without unloading or deleting the current model.
    let (status, body) =
        studio.manage(reqwest::Method::DELETE, "/api/v1/models/flux-2-klein-4b/files").await;
    assert_eq!(status, StatusCode::OK, "{body}");
    let worker: WorkerInfo = serde_json::from_value(body).unwrap();
    let status = worker.status.unwrap();
    assert_eq!(status.model.id.as_deref(), Some("flux-2-klein-4b-nf4"));
    let state = |id| status.files.iter().find(|f| f.model == id).unwrap().state;
    assert_eq!(state("flux-2-klein-4b"), FilesState::Missing);
    assert_eq!(state("flux-2-klein-4b-nf4"), FilesState::Complete);
}

#[tokio::test]
async fn gpu_jobs_run_one_at_a_time_in_arrival_order() {
    let studio = Studio::start(SLOW, TEST_BUDGET).await;

    let mut ids = Vec::new();
    for seed in 0..3 {
        let params = json!({ "prompt": "a queue of pictures", "seed": seed, "width": 256 });
        ids.push(studio.create("image.generate", params).await.id);
    }

    // Look at the whole queue over and over until it is empty: two jobs running at the same
    // time would show up in some snapshot.
    let started = Instant::now();
    loop {
        let jobs: Vec<Job> =
            studio.jobs().await.into_iter().filter(|job| ids.contains(&job.id)).collect();
        let running = jobs.iter().filter(|job| job.state == JobState::Running).count();
        assert!(running <= 1, "two jobs run at once: {jobs:#?}");
        if jobs.iter().all(|job| job.state.is_final()) {
            break;
        }
        assert!(started.elapsed() < PATIENCE, "the queue did not drain: {jobs:#?}");
        tokio::time::sleep(Duration::from_millis(5)).await;
    }

    let mut previous_end = None;
    for id in &ids {
        let job = studio.job(id).await;
        assert_eq!(job.state, JobState::Succeeded, "{job:#?}");
        let (started, ended) = (job.started_at.unwrap(), job.ended_at.unwrap());
        if let Some(previous_end) = previous_end {
            assert!(started >= previous_end, "job {id} started before the previous one ended");
        }
        previous_end = Some(ended);
    }
}

#[tokio::test]
async fn a_queued_job_is_cancelled_at_once_and_a_running_one_ends_cancelled() {
    let studio = Studio::start(SLOW, TEST_BUDGET).await;

    let first = studio.create("image.generate", image_params()).await;
    let second = studio.create("image.generate", image_params()).await;
    studio.wait_for_state(&first.id, JobState::Running).await;

    // The second job waits behind the first: cancelling it needs no worker.
    let (status, body) = studio.cancel(&second.id).await;
    assert_eq!(status, StatusCode::OK);
    let answer: Job = serde_json::from_value(body).expect("a job");
    assert_eq!(answer.state, JobState::Cancelled);
    assert_eq!(studio.job(&second.id).await.state, JobState::Cancelled);

    // The first one stops at its worker's next checkpoint.
    let (status, _) = studio.cancel(&first.id).await;
    assert_eq!(status, StatusCode::OK);
    let cancelled = studio.wait_for_state(&first.id, JobState::Cancelled).await;
    assert!(cancelled.ended_at.is_some());
    assert!(cancelled.result.is_none());

    for id in [&first.id, &second.id] {
        let (status, body) = studio.cancel(id).await;
        assert_eq!(status, StatusCode::CONFLICT);
        let error: ApiError = serde_json::from_value(body).expect("an API error");
        assert_eq!(error.error.code, ErrorCode::Conflict);
    }
}

#[tokio::test]
async fn a_job_is_cancelled_at_once_while_a_model_is_being_parked() {
    let studio = Studio::start(SLOW, Some((16_000, 64_000))).await;
    let image = studio.create("image.generate", image_params()).await;
    let image = studio.wait_for_state(&image.id, JobState::Succeeded).await;

    // The shape model needs the room the image model takes: the image worker is asked to park
    // it, which takes that worker a while (0.6 s at this speed).
    let shape = studio.create("shape.generate", json!({ "image": artefact_path(&image) })).await;
    tokio::time::sleep(Duration::from_millis(100)).await;

    let (status, body) = studio.cancel(&shape.id).await;
    assert_eq!(status, StatusCode::OK);
    let answer: Job = serde_json::from_value(body).expect("a job");
    assert_eq!(answer.state, JobState::Cancelled);

    // The answer came while the model was still on its way out: nobody waited for it.
    let still_parking = worker_status(&studio.http, &studio.image_url).await;
    assert_eq!(still_parking.model.placement, Placement::Gpu);
}

/// The start of a PNG file. The control plane reads the signature only; decoding is a worker's
/// business.
const PNG_START: &[u8] = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR";

#[tokio::test]
async fn an_imported_picture_is_a_finished_job_that_a_shape_job_can_use() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    let (status, body) = studio.import(PNG_START.to_vec(), "my cat.png").await;
    assert_eq!(status, StatusCode::CREATED, "{body}");
    let imported: Job = serde_json::from_value(body).expect("a job");
    assert_eq!(imported.task, "image.import");
    assert_eq!(imported.state, JobState::Succeeded);
    assert_eq!(imported.worker, "glaise");
    assert_eq!(imported.params["file_name"], "my cat.png");
    let artefact = &imported.result.as_ref().expect("a result").artefacts[0];
    assert_eq!((artefact.role.as_str(), artefact.media_type.as_str()), ("image", "image/png"));
    assert_eq!(artefact.path, format!("jobs/{}/image.png", imported.id));

    // It is stored, listed with the other jobs, and served back byte for byte.
    assert_eq!(studio.job(&imported.id).await, imported);
    let file = studio.get(&format!("/api/v1/files/{}", artefact.path)).await;
    assert_eq!(file.headers()["content-type"], "image/png");
    assert_eq!(file.bytes().await.expect("the file"), PNG_START);

    let shape = studio.create("shape.generate", json!({ "image": artefact.path })).await;
    studio.wait_for_state(&shape.id, JobState::Succeeded).await;
}

#[tokio::test]
async fn the_stored_name_of_an_import_comes_from_its_content_not_from_the_client() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    // A JPEG sent under a name that tries to leave the folder and to pass for a page.
    let jpeg = b"\xff\xd8\xff\xe0\0\x10JFIF".to_vec();
    let (status, body) = studio.import(jpeg, "../../evil.html").await;
    assert_eq!(status, StatusCode::CREATED, "{body}");
    let imported: Job = serde_json::from_value(body).expect("a job");
    let artefact = &imported.result.as_ref().expect("a result").artefacts[0];
    assert_eq!(artefact.path, format!("jobs/{}/image.jpg", imported.id));
    assert_eq!(artefact.media_type, "image/jpeg");
    assert_eq!(imported.params["file_name"], "../../evil.html"); // kept as a fact, nothing more
}

#[tokio::test]
async fn a_file_that_is_not_a_picture_is_refused() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    for bytes in [b"<svg xmlns=\"http://www.w3.org/2000/svg\"/>".to_vec(), Vec::new()] {
        let (status, body) = studio.import(bytes, "drawing.png").await;
        assert_eq!(status, StatusCode::BAD_REQUEST);
        let error: ApiError = serde_json::from_value(body).expect("an API error");
        assert_eq!(error.error.code, ErrorCode::InvalidParams);
    }
    assert!(studio.jobs().await.is_empty(), "a refused file leaves no job behind");
}

#[tokio::test]
async fn a_picture_over_the_size_limit_is_refused_with_a_json_error() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    let mut too_large = PNG_START.to_vec();
    too_large.resize(64 * 1024 * 1024 + 1, 0);
    let (status, body) = studio.import(too_large, "huge.png").await;
    assert_eq!(status, StatusCode::PAYLOAD_TOO_LARGE);
    let error: ApiError = serde_json::from_value(body).expect("an API error");
    assert_eq!(error.error.code, ErrorCode::InvalidParams);
}

#[tokio::test]
async fn a_job_belongs_to_the_creation_of_the_job_whose_file_it_was_given() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let [image, shape, export] = studio.run_line().await;

    assert_eq!((image.parent.as_deref(), image.creation.as_str()), (None, image.id.as_str()));
    assert_eq!(shape.parent.as_deref(), Some(image.id.as_str()));
    assert_eq!(export.parent.as_deref(), Some(shape.id.as_str()));
    assert_eq!(
        (shape.creation.as_str(), export.creation.as_str()),
        (image.id.as_str(), image.id.as_str())
    );

    let creation: Creation = studio.get_json(&format!("/api/v1/creations/{}", image.id)).await;
    let ids: Vec<&str> = creation.jobs.iter().map(|job| job.id.as_str()).collect();
    assert_eq!(ids, [image.id.as_str(), shape.id.as_str(), export.id.as_str()]);
    assert_eq!(creation.updated_at, export.created_at);
    assert_eq!(
        studio.get(&format!("/api/v1/creations/{}", shape.id)).await.status(),
        StatusCode::NOT_FOUND
    );
}

#[tokio::test]
async fn a_picture_redrawn_from_another_starts_a_creation_that_outlives_its_source() {
    let studio = Studio::start(FAST, None).await;
    let photo = studio.create("image.generate", image_params()).await;
    let photo = studio.wait_for_state(&photo.id, JobState::Succeeded).await;
    let source = artefact_path(&photo);

    // The front picture of a character is a new entry of the library that knows its source,
    // and the back view that comes with it (a step) stays in the creation of the front.
    let request = json!({
        "task": "image.character",
        "params": { "image": source, "subject": "the knight" },
        "then": [{ "task": "image.view", "params": { "view": "back" }, "param": "image", "role": "image" }]
    });
    let response = studio.http.post(studio.url("/api/v1/jobs")).json(&request).send().await;
    let front: Job = response.expect("request").json().await.expect("a job");
    assert_eq!((front.parent.as_deref(), front.creation.as_str()), (None, front.id.as_str()));
    assert_eq!(front.source.as_deref(), Some(photo.id.as_str()));
    studio.wait_for_state(&front.id, JobState::Succeeded).await;
    let started = Instant::now();
    let back = loop {
        let creation: Creation = studio.get_json(&format!("/api/v1/creations/{}", front.id)).await;
        if let Some(back) = creation.jobs.into_iter().find(|job| job.task == "image.view") {
            break back;
        }
        assert!(started.elapsed() < PATIENCE, "the back view was never created");
        tokio::time::sleep(Duration::from_millis(10)).await;
    };
    assert_eq!(back.parent.as_deref(), Some(front.id.as_str()));
    assert_eq!(back.source, None);
    studio.wait_for_state(&back.id, JobState::Succeeded).await;

    // An edit and a piece are entries of their own too.
    let edit = studio.create("image.edit", json!({ "image": source, "instruction": "no helmet" }));
    let edit = edit.await;
    let piece = studio.create("image.piece", json!({ "image": source, "role": "head_hair" })).await;
    for job in [&edit, &piece] {
        assert_eq!(
            (job.source.as_deref(), job.creation.as_str()),
            (Some(photo.id.as_str()), job.id.as_str())
        );
        studio.wait_for_state(&job.id, JobState::Succeeded).await;
    }
    assert_eq!(studio.creations("").await.len(), 4);

    // Deleting the photograph deletes it alone: what was drawn from it stays.
    let (status, body) = studio.delete(&photo.id).await;
    assert_eq!(status, StatusCode::OK, "{body}");
    let deleted: Deleted = serde_json::from_value(body).expect("a deletion");
    assert_eq!(deleted.jobs, std::slice::from_ref(&photo.id));
    assert_eq!(studio.creations("").await.len(), 3);
    assert_eq!(studio.job(&front.id).await.source.as_deref(), Some(photo.id.as_str()));
}

#[tokio::test]
async fn the_pieces_of_a_character_are_placed_then_merged_into_a_model_of_its_creation() {
    let studio = Studio::start(FAST, None).await;
    let master = studio.create("image.generate", image_params()).await;
    let master = studio.wait_for_state(&master.id, JobState::Succeeded).await;
    let picture = artefact_path(&master);

    // Two pieces, each an entry of its own with its 3D model.
    let mut pieces = Vec::new();
    for role in ["body", "arm"] {
        let piece = studio.create("image.piece", json!({ "image": picture, "role": role })).await;
        let piece = studio.wait_for_state(&piece.id, JobState::Succeeded).await;
        let model = studio.create("shape.generate", json!({ "image": artefact_path(&piece) }));
        let model = studio.wait_for_state(&model.await.id, JobState::Succeeded).await;
        assert_eq!(model.creation, piece.id);
        pieces.push((role, artefact_path(&model)));
    }

    // Placing needs no model: it runs on the CPU lane, and answers with one file.
    let asked: Vec<Value> = pieces
        .iter()
        .map(|(role, model)| json!({ "id": role, "model": model, "role": role }))
        .collect();
    let place = studio.create("assembly.place", json!({ "master": picture, "pieces": asked }));
    let place = studio.wait_for_state(&place.await.id, JobState::Succeeded).await;
    assert_eq!(place.creation, master.id);
    let placement = &place.result.as_ref().expect("a result").artefacts[0];
    assert_eq!(placement.role, "placement");
    let response = studio.get(&format!("/api/v1/files/{}", placement.path)).await;
    let placed: Value = response.json().await.expect("a placement");
    let placed = placed["pieces"].as_array().expect("pieces");
    assert_eq!(placed.len(), 3, "the arm comes twice, the second mirrored");

    // The merged model is a 3D model of the creation of the whole character.
    let merged: Vec<Value> = placed
        .iter()
        .map(|piece| {
            let role = piece["role"].as_str().expect("a role");
            let model = &pieces.iter().find(|(name, _)| *name == role).expect("a piece").1;
            json!({ "model": model, "role": role, "matrix": piece["matrix"] })
        })
        .collect();
    let merge = studio.create("assembly.merge", json!({ "master": picture, "pieces": merged }));
    let merge = studio.wait_for_state(&merge.await.id, JobState::Succeeded).await;
    assert_eq!(
        (merge.creation.as_str(), merge.parent.as_deref()),
        (&*master.id, Some(&*master.id))
    );
    // Beside the model, a board of its views, so that it can be seen and reviewed.
    let roles: Vec<&str> = merge
        .result
        .as_ref()
        .expect("a result")
        .artefacts
        .iter()
        .map(|artefact| artefact.role.as_str())
        .collect();
    assert_eq!(roles, ["model", "views"]);
    assert_eq!(studio.creations("").await.len(), 3);
}

#[tokio::test]
async fn a_review_of_a_picture_joins_its_creation_and_carries_its_marks() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let image = studio.create("image.generate", image_params()).await;
    let image = studio.wait_for_state(&image.id, JobState::Succeeded).await;
    let picture = &image.result.as_ref().expect("a result").artefacts[0].path;

    let params = json!({ "image": picture, "request": "a blue teapot", "language": "fr" });
    let review = studio.create("image.review", params).await;
    assert_eq!(review.worker, "judge");
    assert_eq!(
        (review.parent.as_deref(), review.creation.as_str()),
        (Some(&*image.id), &*image.id)
    );
    let review = studio.wait_for_state(&review.id, JobState::Succeeded).await;

    // The review is the whole result: marks and words, and no file.
    let result = review.result.expect("a result");
    assert!(result.artefacts.is_empty());
    let opinion: Review =
        serde_json::from_value(result.metadata[REVIEW_KEY].clone()).expect("a review");
    assert!(opinion.score <= 100);
    assert_eq!(opinion.score, glaise_core::review::score(&opinion.criteria, &opinion.defects));
    assert_eq!(opinion.criteria.len(), 5);
    assert_eq!(opinion.language, "en", "the simulated judge only writes English, and says so");

    // Asked for, the library puts the reviewed picture before one that was never reviewed,
    // although that one is more recent.
    let other = studio.create("image.generate", image_params()).await;
    let other = studio.wait_for_state(&other.id, JobState::Succeeded).await;
    let by_mark: Vec<String> =
        studio.creations("?sort=mark").await.into_iter().map(|c| c.id).collect();
    assert_eq!(by_mark, [image.id.clone(), other.id.clone()]);
    let (status, _) = studio.delete(&other.id).await;
    assert_eq!(status, StatusCode::OK);

    // A review is not a 3D model, and it goes away with the picture it judged.
    assert_eq!(studio.creations("?models=with").await.len(), 0);
    assert_eq!(studio.creations("?models=without").await.len(), 1);
    let (status, deleted) = studio.delete(&image.id).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(deleted["jobs"], json!([image.id, review.id]));
}

#[tokio::test]
async fn a_review_of_a_model_hangs_under_the_model_and_is_not_the_mark_of_the_picture() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let image = studio.create("image.generate", image_params()).await;
    let image = studio.wait_for_state(&image.id, JobState::Succeeded).await;
    let picture = image.result.as_ref().expect("a result").artefacts[0].path.clone();
    let model = studio.create("shape.generate", json!({ "image": picture })).await;
    let model = studio.wait_for_state(&model.id, JobState::Succeeded).await;

    // Every model comes with the board of its views.
    let files = &model.result.as_ref().expect("a result").artefacts;
    let board = files.iter().find(|file| file.role == "views").expect("a board of views");
    assert_eq!(studio.get(&format!("/api/v1/files/{}", board.path)).await.status(), StatusCode::OK);

    // The review names the board and the picture: it descends from the model, not the picture.
    let params = json!({ "board": board.path, "reference": picture, "language": "en" });
    let review = studio.create("model.review", params).await;
    assert_eq!(
        (review.parent.as_deref(), review.creation.as_str()),
        (Some(&*model.id), &*image.id)
    );
    let review = studio.wait_for_state(&review.id, JobState::Succeeded).await;
    let result = review.result.expect("a result");
    assert!(result.artefacts.is_empty());
    let opinion: Review =
        serde_json::from_value(result.metadata[REVIEW_KEY].clone()).expect("a review");
    let keys: Vec<&str> = opinion.criteria.iter().map(|c| c.key.as_str()).collect();
    assert_eq!(keys, ["geometry", "all_sides", "anatomy", "fidelity", "textures"]);
    assert_eq!(opinion.score, glaise_core::review::score(&opinion.criteria, &opinion.defects));

    // The mark of a creation in the library stays the one of its picture: a creation whose
    // picture was reviewed comes before this one, whose model alone was.
    let other = studio.create("image.generate", image_params()).await;
    let other = studio.wait_for_state(&other.id, JobState::Succeeded).await;
    let other_picture = &other.result.as_ref().expect("a result").artefacts[0].path;
    let other_review = studio.create("image.review", json!({ "image": other_picture })).await;
    studio.wait_for_state(&other_review.id, JobState::Succeeded).await;
    let model_again = studio.create("shape.generate", json!({ "image": picture })).await;
    studio.wait_for_state(&model_again.id, JobState::Succeeded).await;
    let by_mark: Vec<String> =
        studio.creations("?sort=mark").await.into_iter().map(|c| c.id).collect();
    assert_eq!(by_mark, [other.id.clone(), image.id.clone()]);

    // The review goes away with the model it judged; the picture stays.
    let (status, deleted) = studio.delete(&model.id).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(deleted["jobs"], json!([model.id, review.id]));
    assert_eq!(studio.creations("").await.len(), 2);
}

#[tokio::test]
async fn the_library_lists_creations_latest_first_and_searches_their_first_job() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let teapot = studio.create("image.generate", image_params()).await;
    studio.wait_for_state(&teapot.id, JobState::Succeeded).await;
    let (status, body) = studio.import(PNG_START.to_vec(), "Holiday cat.png").await;
    assert_eq!(status, StatusCode::CREATED, "{body}");
    let cat: Job = serde_json::from_value(body).expect("a job");

    let ids =
        |creations: Vec<Creation>| -> Vec<String> { creations.into_iter().map(|c| c.id).collect() };
    assert_eq!(ids(studio.creations("").await), [cat.id.as_str(), teapot.id.as_str()]);
    assert_eq!(ids(studio.creations("?search=TEAPOT").await), [teapot.id.as_str()]);
    assert_eq!(ids(studio.creations("?search=holiday%20cat").await), [cat.id.as_str()]);
    assert!(studio.creations("?search=nothing%20like%20it").await.is_empty());
    assert_eq!(studio.creations("?limit=1").await.len(), 1);

    // Filters narrow it by where the picture came from.
    assert_eq!(ids(studio.creations("?picture=brought").await), [cat.id.as_str()]);
    assert_eq!(ids(studio.creations("?picture=generated").await), [teapot.id.as_str()]);
    assert!(studio.creations("?models=with").await.is_empty());

    // Something made from the older creation brings it back to the top.
    let teapot_file = artefact_path(&studio.job(&teapot.id).await);
    let shape = studio.create("shape.generate", json!({ "image": teapot_file })).await;
    studio.wait_for_state(&shape.id, JobState::Succeeded).await;
    assert_eq!(ids(studio.creations("").await), [teapot.id.as_str(), cat.id.as_str()]);

    // And by whether a 3D model was made; the order can follow when creations started instead.
    assert_eq!(ids(studio.creations("?models=with").await), [teapot.id.as_str()]);
    assert_eq!(ids(studio.creations("?models=without&picture=brought").await), [cat.id.as_str()]);
    assert_eq!(ids(studio.creations("?sort=newest").await), [cat.id.as_str(), teapot.id.as_str()]);
    assert_eq!(ids(studio.creations("?sort=oldest").await), [teapot.id.as_str(), cat.id.as_str()]);
    assert_eq!(
        studio.get("/api/v1/creations?sort=sideways").await.status(),
        StatusCode::BAD_REQUEST
    );
}

#[tokio::test]
async fn deleting_a_job_deletes_what_was_made_from_it_and_their_files() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let [image, shape, export] = studio.run_line().await;
    let model_file = format!("/api/v1/files/{}", artefact_path(&export));
    assert_eq!(studio.get(&model_file).await.status(), StatusCode::OK);
    let mut events = studio.events().await;

    let (status, body) = studio.delete(&shape.id).await;
    assert_eq!(status, StatusCode::OK, "{body}");
    let deleted: Deleted = serde_json::from_value(body).expect("a deletion");
    assert_eq!(deleted.jobs, [shape.id.clone(), export.id.clone()]);

    // The picture stays, alone in its creation; the model, its export and their files are gone.
    let creation: Creation = studio.get_json(&format!("/api/v1/creations/{}", image.id)).await;
    assert_eq!(creation.jobs.len(), 1);
    assert_eq!(
        studio.get(&format!("/api/v1/jobs/{}", export.id)).await.status(),
        StatusCode::NOT_FOUND
    );
    assert_eq!(studio.get(&model_file).await.status(), StatusCode::NOT_FOUND);
    assert!(!studio.data_dir.path().join("jobs").join(&shape.id).exists());
    assert!(studio.data_dir.path().join("jobs").join(&image.id).exists());

    // Every client is told, so that an open interface forgets them too.
    let told = events.next_matching(|event| matches!(event, Event::Deleted { .. })).await;
    assert_eq!(told, Event::Deleted { jobs: deleted.jobs });

    // Deleting the first job deletes the creation; a second attempt finds nothing.
    assert_eq!(studio.delete(&image.id).await.0, StatusCode::OK);
    assert!(studio.creations("").await.is_empty());
    let (status, body) = studio.delete(&image.id).await;
    assert_eq!(status, StatusCode::NOT_FOUND);
    let error: ApiError = serde_json::from_value(body).expect("an API error");
    assert_eq!(error.error.code, ErrorCode::NotFound);
}

#[tokio::test]
async fn a_line_with_a_job_still_at_work_cannot_be_deleted() {
    let studio = Studio::start(SLOW, TEST_BUDGET).await;
    let image = studio.create("image.generate", image_params()).await;
    let image = studio.wait_for_state(&image.id, JobState::Succeeded).await;
    let shape = studio.create("shape.generate", json!({ "image": artefact_path(&image) })).await;

    // Both are in the library while at work.
    assert_eq!(studio.creations("").await.len(), 1);

    // Asked on the picture, refused because of the model being made from it.
    let (status, body) = studio.delete(&image.id).await;
    assert_eq!(status, StatusCode::CONFLICT);
    let error: ApiError = serde_json::from_value(body).expect("an API error");
    assert_eq!(error.error.code, ErrorCode::Conflict);
    assert_eq!(studio.jobs().await.len(), 2, "nothing was deleted");

    studio.cancel(&shape.id).await;
    studio.wait_for_state(&shape.id, JobState::Cancelled).await;
    assert_eq!(studio.delete(&image.id).await.0, StatusCode::OK);
}

#[tokio::test]
async fn a_picture_that_was_cancelled_is_not_in_the_library() {
    let studio = Studio::start(SLOW, TEST_BUDGET).await;
    let image = studio.create("image.generate", image_params()).await;
    assert_eq!(studio.creations("").await.len(), 1, "listed while it may still give a picture");

    studio.cancel(&image.id).await;
    studio.wait_for_state(&image.id, JobState::Cancelled).await;
    assert!(studio.creations("").await.is_empty());
    // It is still a job, and can be deleted as one.
    assert_eq!(studio.jobs().await.len(), 1);
    assert_eq!(studio.delete(&image.id).await.0, StatusCode::OK);
}

#[tokio::test]
async fn a_job_cannot_be_cancelled_once_it_has_succeeded() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    let job = studio.create("image.generate", image_params()).await;
    studio.wait_for_state(&job.id, JobState::Succeeded).await;

    let (status, body) = studio.cancel(&job.id).await;
    assert_eq!(status, StatusCode::CONFLICT);
    let error: ApiError = serde_json::from_value(body).expect("an API error");
    assert_eq!(error.error.code, ErrorCode::Conflict);
    assert_eq!(studio.job(&job.id).await.state, JobState::Succeeded);
}

#[tokio::test]
async fn a_simulated_out_of_memory_fails_the_job_with_that_error_code() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    let params = json!({ "prompt": "too big", "simulate_failure": "out_of_memory" });
    let job = studio.create("image.generate", params).await;
    let failed = studio.wait_for_state(&job.id, JobState::Failed).await;

    assert_eq!(error_of(&failed).0, ErrorCode::OutOfMemory);
    assert!(failed.progress.is_none());
    assert!(failed.ended_at.is_some());
}

#[tokio::test]
async fn bad_requests_get_a_json_error_with_a_stable_code() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    let (status, body) = studio.try_create("music.generate", json!({})).await;
    assert_eq!(status, StatusCode::BAD_REQUEST);
    let error: ApiError = serde_json::from_value(body).expect("an API error");
    assert_eq!(error.error.code, ErrorCode::InvalidParams);

    let response = studio.get("/api/v1/jobs/no-such-job").await;
    assert_eq!(response.status(), StatusCode::NOT_FOUND);
    let error: ApiError = response.json().await.expect("an API error");
    assert_eq!(error.error.code, ErrorCode::NotFound);

    let response = studio.get("/api/v1/no-such-endpoint").await;
    assert_eq!(response.status(), StatusCode::NOT_FOUND);
    let error: ApiError = response.json().await.expect("an API error");
    assert_eq!(error.error.code, ErrorCode::NotFound);

    assert_eq!(studio.get("/healthz").await.status(), StatusCode::OK);
}

/// Reads server-sent events from a response, one at a time.
struct EventStream {
    response: reqwest::Response,
    buffer: String,
}

impl EventStream {
    /// The next event as its name and its JSON data. Comments (keep-alives) are skipped.
    async fn next(&mut self) -> (String, Event) {
        loop {
            while let Some(end) = self.buffer.find("\n\n") {
                let block: String = self.buffer.drain(..end + 2).collect();
                let field = |name: &str| {
                    let prefix = format!("{name}:");
                    block.lines().find_map(|line| line.strip_prefix(&prefix)).map(str::trim)
                };
                if let (Some(name), Some(data)) = (field("event"), field("data")) {
                    let event = serde_json::from_str(data)
                        .unwrap_or_else(|error| panic!("bad event data {data:?}: {error}"));
                    return (name.to_string(), event);
                }
            }
            let chunk = self.response.chunk().await.expect("a readable stream");
            let chunk = chunk.expect("the stream ended too early");
            self.buffer.push_str(&String::from_utf8_lossy(&chunk));
        }
    }

    /// The next event that `wanted` accepts; the others are skipped.
    async fn next_matching(&mut self, wanted: impl Fn(&Event) -> bool) -> Event {
        let search = async {
            loop {
                let (_name, event) = self.next().await;
                if wanted(&event) {
                    return event;
                }
            }
        };
        tokio::time::timeout(PATIENCE, search).await.expect("the expected event never came")
    }
}

#[tokio::test]
async fn the_event_stream_opens_with_workers_then_follows_a_job_to_its_end() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    let response = studio.get("/api/v1/events").await;
    assert_eq!(response.status(), StatusCode::OK);
    let mut stream = EventStream { response, buffer: String::new() };

    let reading = async {
        let (name, event) = stream.next().await;
        assert_eq!(name, "workers");
        assert!(matches!(event, Event::Workers { .. }), "{event:?}");

        // The stream is subscribed once the headers are in, so no event of this job is missed.
        let created = studio.create("image.generate", image_params()).await;
        let mut states = Vec::new();
        loop {
            let (name, event) = stream.next().await;
            if let Event::Job { job } = event {
                assert_eq!(name, "job");
                assert_eq!(job.id, created.id);
                states.push(job.state);
                if job.state.is_final() {
                    return states;
                }
            }
        }
    };
    let states = tokio::time::timeout(Duration::from_secs(20), reading)
        .await
        .expect("the event stream should carry the whole job");

    assert_eq!(states.first(), Some(&JobState::Queued));
    assert_eq!(states.last(), Some(&JobState::Succeeded));
}

#[tokio::test]
async fn a_worker_that_comes_back_changed_is_read_again() {
    // The judge is started here, so that it can be stopped and replaced on the same address.
    let data_dir = TempDir::new().expect("temporary data directory");
    let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind a worker");
    let address = listener.local_addr().expect("worker address");
    let folder = data_dir.path().to_path_buf();
    let config = move |profile| WorkerConfig {
        profile,
        data_dir: folder.clone(),
        speed: FAST,
        vram_total_mb: glaise_mock_worker::DEFAULT_VRAM_MB,
    };
    let (stop, stopped) = oneshot::channel::<()>();
    let first =
        tokio::spawn(glaise_mock_worker::serve(listener, config(ProfileKind::Judge), async {
            let _ = stopped.await;
        }));
    let image_url = start_worker(ProfileKind::Image, &data_dir, FAST).await;
    let shape_url = start_worker(ProfileKind::Shape, &data_dir, FAST).await;
    let judge_url = format!("http://{address}");
    let rig_url = start_worker(ProfileKind::Rig, &data_dir, FAST).await;
    let animation_url = start_worker(ProfileKind::Animation, &data_dir, FAST).await;
    let assembly_url = start_worker(ProfileKind::Assembly, &data_dir, FAST).await;
    let http = reqwest::Client::new();
    let plane = None;
    let mut studio = Studio {
        image_url,
        shape_url,
        judge_url,
        rig_url,
        animation_url,
        assembly_url,
        data_dir,
        http,
        plane,
    };
    studio.start_plane(None).await;
    assert_eq!(studio.tasks_of("judge").await, ["image.review", "model.review"]);

    // It goes away, and the control plane sees it gone.
    stop.send(()).expect("stop the worker");
    first.await.expect("worker task").expect("worker stopped cleanly");
    let started = Instant::now();
    while studio.system().await.workers.iter().any(|w| w.name == "judge" && w.reachable) {
        assert!(started.elapsed() < PATIENCE, "the absence was never seen");
        tokio::time::sleep(Duration::from_millis(10)).await;
    }

    // Another worker answers at the same address: what it offers replaces what was known.
    let listener = TcpListener::bind(address).await.expect("bind the same address again");
    let replacement = config(ProfileKind::Image);
    tokio::spawn(glaise_mock_worker::serve(listener, replacement, std::future::pending()));
    let started = Instant::now();
    while studio.tasks_of("judge").await.first().map(String::as_str) != Some("image.generate") {
        assert!(started.elapsed() < PATIENCE, "the new manifest was never read");
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
}

/// A shape worker served from `listener` until `stop` is used.
fn serve_shape(
    listener: TcpListener,
    data_dir: &TempDir,
) -> (JoinHandle<std::io::Result<()>>, oneshot::Sender<()>) {
    let config = WorkerConfig {
        profile: ProfileKind::Shape,
        data_dir: data_dir.path().to_path_buf(),
        speed: FAST,
        vram_total_mb: glaise_mock_worker::DEFAULT_VRAM_MB,
    };
    let (stop, stopped) = oneshot::channel::<()>();
    let task = tokio::spawn(glaise_mock_worker::serve(listener, config, async {
        let _ = stopped.await;
    }));
    (task, stop)
}

/// A worker in front of `target` that passes every request on, except its settings, which it
/// refuses with an answer that quotes a token, as a careless worker could.
async fn refusing_settings(target: String) -> String {
    use axum::body::Bytes;
    use axum::http::{Method, Uri};
    let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind a worker");
    let url = format!("http://{}", listener.local_addr().expect("worker address"));
    let http = reqwest::Client::new();
    let refuse = || async {
        let quote = json!({ "error": { "code": "internal", "message": "bad token hf_secret_x" } });
        (StatusCode::INTERNAL_SERVER_ERROR, axum::Json(quote))
    };
    let pass_on = move |method: Method, uri: Uri, body: Bytes| {
        let (http, target) = (http.clone(), target.clone());
        async move {
            let request = http.request(method, format!("{target}{uri}")).body(body);
            let response = request.header("content-type", "application/json").send().await;
            let response = response.expect("the worker behind answers");
            (response.status(), response.bytes().await.expect("a body"))
        }
    };
    let router =
        axum::Router::new().route("/v1/config", axum::routing::post(refuse)).fallback(pass_on);
    tokio::spawn(async move { axum::serve(listener, router).await });
    url
}

/// Workers and control plane, the shape worker at `shape_url`.
async fn studio_with_shape(data_dir: TempDir, shape_url: String) -> Studio {
    let mut studio = Studio {
        image_url: start_worker(ProfileKind::Image, &data_dir, FAST).await,
        shape_url,
        judge_url: start_worker(ProfileKind::Judge, &data_dir, FAST).await,
        rig_url: start_worker(ProfileKind::Rig, &data_dir, FAST).await,
        animation_url: start_worker(ProfileKind::Animation, &data_dir, FAST).await,
        assembly_url: start_worker(ProfileKind::Assembly, &data_dir, FAST).await,
        data_dir,
        http: reqwest::Client::new(),
        plane: None,
    };
    studio.start_plane(TEST_BUDGET).await;
    studio
}

impl Studio {
    async fn wait_until_shape_is_unreachable(&self) {
        let started = Instant::now();
        while self.system().await.workers.iter().any(|w| w.name == "shape" && w.reachable) {
            assert!(started.elapsed() < PATIENCE, "the absence was never seen");
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    }
}

#[tokio::test]
async fn a_queued_job_of_a_silent_worker_fails_and_lets_the_jobs_behind_it_start() {
    let data_dir = TempDir::new().expect("temporary data directory");
    let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind a worker");
    let shape_url = format!("http://{}", listener.local_addr().expect("worker address"));
    let (shape, stop) = serve_shape(listener, &data_dir);
    let studio = studio_with_shape(data_dir, shape_url).await;
    let picture = studio.create("image.generate", image_params()).await;
    let picture = studio.wait_for_state(&picture.id, JobState::Succeeded).await;

    stop.send(()).expect("stop the worker");
    shape.await.expect("worker task").expect("worker stopped cleanly");
    studio.wait_until_shape_is_unreachable().await;

    // First in the GPU line, its jobs would hold every GPU job behind them for ever. Both go
    // at once when the grace is over.
    let path = artefact_path(&picture);
    let models = [
        studio.create("shape.generate", json!({ "image": path })).await,
        studio.create("shape.generate", json!({ "image": path })).await,
    ];
    let behind = studio.create("image.generate", image_params()).await;
    for model in models {
        let model = studio.wait_for_end(&model.id).await;
        assert_eq!(model.state, JobState::Failed, "{model:#?}");
        assert_eq!(
            error_of(&model),
            (ErrorCode::WorkerUnavailable, "its worker stopped answering".into())
        );
    }
    let behind = studio.wait_for_end(&behind.id).await;
    assert_eq!(behind.state, JobState::Succeeded, "{behind:#?}");
}

#[tokio::test]
async fn a_queued_job_runs_when_its_worker_is_back_within_the_grace() {
    let data_dir = TempDir::new().expect("temporary data directory");
    let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind a worker");
    let address = listener.local_addr().expect("worker address");
    let (shape, stop) = serve_shape(listener, &data_dir);
    let studio = studio_with_shape(data_dir, format!("http://{address}")).await;
    let picture = studio.create("image.generate", image_params()).await;
    let picture = studio.wait_for_state(&picture.id, JobState::Succeeded).await;

    stop.send(()).expect("stop the worker");
    shape.await.expect("worker task").expect("worker stopped cleanly");
    studio.wait_until_shape_is_unreachable().await;
    let model = studio.create("shape.generate", json!({ "image": artefact_path(&picture) })).await;

    // Back on the same address well within the grace of one second.
    let listener = TcpListener::bind(address).await.expect("bind the same address again");
    let (_shape, _stop) = serve_shape(listener, &studio.data_dir);
    let model = studio.wait_for_end(&model.id).await;
    assert_eq!(model.state, JobState::Succeeded, "{model:#?}");
}

#[tokio::test]
async fn a_queued_job_of_a_worker_that_refuses_its_settings_fails_without_quoting_it() {
    let data_dir = TempDir::new().expect("temporary data directory");
    let shape = start_worker(ProfileKind::Shape, &data_dir, FAST).await;
    let studio = studio_with_shape(data_dir, refusing_settings(shape).await).await;
    let picture = studio.create("image.generate", image_params()).await;
    let picture = studio.wait_for_state(&picture.id, JobState::Succeeded).await;

    let model = studio.create("shape.generate", json!({ "image": artefact_path(&picture) })).await;
    let behind = studio.create("image.generate", image_params()).await;
    let model = studio.wait_for_end(&model.id).await;
    assert_eq!(model.state, JobState::Failed, "{model:#?}");
    let (code, message) = error_of(&model);
    assert_eq!(code, ErrorCode::WorkerUnavailable);
    assert!(message.contains("refuses its settings") && !message.contains("hf_"), "{message}");
    let behind = studio.wait_for_end(&behind.id).await;
    assert_eq!(behind.state, JobState::Succeeded, "{behind:#?}");
}

/// What a worker behind [`late_to_answer_runs`] was asked.
#[derive(Default)]
struct Asked {
    runs: AtomicUsize,
    cancels: AtomicUsize,
}

/// A worker in front of `target` that passes every request on, but answers a run only six
/// seconds after the worker took it: later than the control plane waits. Counts the runs and
/// the cancellations.
async fn late_to_answer_runs(target: String) -> (String, Arc<Asked>) {
    use axum::body::Bytes;
    use axum::http::{Method, Uri};
    let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind a worker");
    let url = format!("http://{}", listener.local_addr().expect("worker address"));
    let asked = Arc::new(Asked::default());
    let (http, counted) = (reqwest::Client::new(), Arc::clone(&asked));
    let pass_on = move |method: Method, uri: Uri, body: Bytes| {
        let (http, target, asked) = (http.clone(), target.clone(), Arc::clone(&counted));
        async move {
            let run = method == Method::POST && uri.path() == "/v1/run";
            if method == Method::POST && uri.path() == "/v1/cancel" {
                asked.cancels.fetch_add(1, Ordering::SeqCst);
            }
            let request = http.request(method, format!("{target}{uri}")).body(body);
            let response = request.header("content-type", "application/json").send().await;
            let response = response.expect("the worker behind answers");
            let (status, body) = (response.status(), response.bytes().await.expect("a body"));
            if run {
                asked.runs.fetch_add(1, Ordering::SeqCst);
                tokio::time::sleep(Duration::from_secs(6)).await;
            }
            (status, body)
        }
    };
    let router = axum::Router::new().fallback(pass_on);
    tokio::spawn(async move { axum::serve(listener, router).await });
    (url, asked)
}

/// A studio whose image worker, of `speed`, answers its runs too late.
async fn studio_with_a_late_image_worker(speed: f32) -> (Studio, Arc<Asked>) {
    let data_dir = TempDir::new().expect("temporary data directory");
    let image = start_worker(ProfileKind::Image, &data_dir, speed).await;
    let (image_url, asked) = late_to_answer_runs(image).await;
    let mut studio = Studio {
        image_url,
        shape_url: start_worker(ProfileKind::Shape, &data_dir, FAST).await,
        judge_url: start_worker(ProfileKind::Judge, &data_dir, FAST).await,
        rig_url: start_worker(ProfileKind::Rig, &data_dir, FAST).await,
        animation_url: start_worker(ProfileKind::Animation, &data_dir, FAST).await,
        assembly_url: start_worker(ProfileKind::Assembly, &data_dir, FAST).await,
        data_dir,
        http: reqwest::Client::new(),
        plane: None,
    };
    studio.start_plane(TEST_BUDGET).await;
    (studio, asked)
}

/// Waits until the worker behind has been asked to run a job: its answer is now held.
async fn wait_for_a_run(asked: &Asked) {
    let started = Instant::now();
    while asked.runs.load(Ordering::SeqCst) == 0 {
        assert!(started.elapsed() < PATIENCE, "the worker was never asked to run the job");
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
}

#[tokio::test]
async fn a_job_whose_run_was_answered_too_late_is_adopted_not_sent_again() {
    let (studio, asked) = studio_with_a_late_image_worker(FAST).await;

    let picture = studio.create("image.generate", image_params()).await;
    let picture = studio.wait_for_end(&picture.id).await;
    assert_eq!(picture.state, JobState::Succeeded, "{picture:#?}");
    assert!(picture.result.is_some());
    assert_eq!(asked.runs.load(Ordering::SeqCst), 1, "the worker was asked to run the job once");
}

#[tokio::test]
async fn a_job_cancelled_while_its_run_is_unanswered_is_cancelled_at_the_worker() {
    // Slow enough that the job still runs when the answer to its run is given up on.
    let (studio, asked) = studio_with_a_late_image_worker(1.0).await;

    let picture = studio.create("image.generate", image_params()).await;
    wait_for_a_run(&asked).await;
    // Waits for the turn that sent the run, then must find the job at the worker.
    let (status, body) = studio.cancel(&picture.id).await;
    assert_eq!(status, StatusCode::OK, "{body}");
    let answer: Job = serde_json::from_value(body).unwrap();
    assert_eq!(answer.state, JobState::Running, "the worker took it: {answer:#?}");

    let picture = studio.wait_for_end(&picture.id).await;
    assert_eq!(picture.state, JobState::Cancelled, "{picture:#?}");
    assert_eq!(asked.cancels.load(Ordering::SeqCst), 1, "the worker was told to cancel");
    assert_eq!(asked.runs.load(Ordering::SeqCst), 1);
}

#[tokio::test]
async fn no_download_replaces_a_run_whose_answer_is_unanswered() {
    let (studio, asked) = studio_with_a_late_image_worker(FAST).await;

    let picture = studio.create("image.generate", image_params()).await;
    wait_for_a_run(&asked).await;
    // The worker ended the run, but its last status read predates it and looks idle.
    let download = "/api/v1/models/flux-2-klein-4b-nf4/download";
    let (status, body) = studio.manage(reqwest::Method::POST, download).await;
    assert_eq!(status, StatusCode::CONFLICT, "{body}");

    let picture = studio.wait_for_end(&picture.id).await;
    assert_eq!(picture.state, JobState::Succeeded, "{picture:#?}");
    assert_eq!(asked.runs.load(Ordering::SeqCst), 1, "the worker was asked to run the job once");
}

#[tokio::test]
async fn a_picture_is_not_deleted_while_an_edit_of_it_waits() {
    let studio = Studio::start(SLOW, TEST_BUDGET).await;
    let picture = studio.create("image.generate", image_params()).await;
    let picture = studio.wait_for_state(&picture.id, JobState::Succeeded).await;

    // A slow job in front keeps the edit waiting. The edit is a creation of its own.
    let _front = studio.create("image.generate", image_params()).await;
    let edit = json!({ "image": artefact_path(&picture), "instruction": "no hat" });
    let edit = studio.create("image.edit", edit).await;
    assert_eq!(edit.source.as_deref(), Some(picture.id.as_str()));

    let (status, body) = studio.delete(&picture.id).await;
    assert_eq!(status, StatusCode::CONFLICT, "{body}");
    let edit = studio.wait_for_end(&edit.id).await;
    assert_eq!(edit.state, JobState::Succeeded, "{edit:#?}");
    let (status, body) = studio.delete(&picture.id).await;
    assert_eq!(status, StatusCode::OK, "once the edit has ended: {body}");
}

#[tokio::test]
async fn a_deletion_does_not_wait_for_the_turn_of_the_engine() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let picture = studio.create("image.generate", image_params()).await;
    let picture = studio.wait_for_state(&picture.id, JobState::Succeeded).await;

    // The engine's turn waits for the workers, which may take seconds to answer.
    let plane = studio.plane.as_ref().expect("a control plane");
    let _turn = plane.app.turn.lock().await;
    let deleted = tokio::time::timeout(Duration::from_secs(5), studio.delete(&picture.id)).await;
    let (status, body) = deleted.expect("the deletion answered while the turn was held");
    assert_eq!(status, StatusCode::OK, "{body}");
}

#[tokio::test]
async fn a_running_job_survives_a_restart_of_the_control_plane() {
    let mut studio = Studio::start(SLOW, TEST_BUDGET).await;

    let job = studio.create("image.generate", image_params()).await;
    studio.wait_for_state(&job.id, JobState::Running).await;

    studio.stop_plane().await;
    studio.start_plane(None).await;

    // Found again at the first turn of the new control plane, then followed to its end.
    let done = studio.wait_for_end(&job.id).await;
    assert_eq!(done.state, JobState::Succeeded, "{done:#?}");
    assert!(done.result.is_some());
}

#[tokio::test]
async fn a_job_its_worker_has_forgotten_is_interrupted() {
    let mut studio = Studio::start(SLOW, TEST_BUDGET).await;

    let job = studio.create("image.generate", image_params()).await;
    studio.wait_for_state(&job.id, JobState::Running).await;
    studio.stop_plane().await;

    // While nobody watches, the job finishes and the worker moves on to another job: its status
    // no longer mentions ours, exactly as after a restart of the worker.
    let started = Instant::now();
    loop {
        let status = worker_status(&studio.http, &studio.image_url).await;
        if status.job.is_some_and(|job: WorkerJob| job.state == WorkerJobState::Succeeded) {
            break;
        }
        assert!(started.elapsed() < PATIENCE, "the worker never finished the job");
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
    let other = json!({
        "job_id": "somebody-else",
        "task": "image.generate",
        "params": image_params(),
        "output_dir": "jobs/somebody-else",
    });
    let accepted = studio.http.post(format!("{}/v1/run", studio.image_url)).json(&other);
    assert_eq!(accepted.send().await.expect("request").status(), StatusCode::OK);

    studio.start_plane(None).await;

    let done = studio.wait_for_end(&job.id).await;
    assert_eq!(done.state, JobState::Interrupted, "{done:#?}");
    assert_eq!(error_of(&done).0, ErrorCode::Interrupted);
    assert!(done.result.is_none());
}

/// A model of a picture, then a rig of that model. Returns the image, shape and rig jobs.
async fn run_to_rig(studio: &Studio) -> [Job; 3] {
    let (image, shape) = studio.run_chain().await;
    let artefacts = &shape.result.as_ref().expect("a result").artefacts;
    let model = artefacts.iter().find(|a| a.role == "model").expect("a model artefact");
    let rig = studio.create("rig.generate", json!({ "model": model.path, "tries": 1 })).await;
    let rig = studio.wait_for_state(&rig.id, JobState::Succeeded).await;
    [image, shape, rig]
}

fn animation_params(rig_path: &str, download: bool) -> Value {
    json!({
        "rig": rig_path,
        "prompt": "a slow turntable",
        "tries": 1,
        "loop": false,
        "download": download,
    })
}

#[tokio::test]
async fn a_rig_hangs_under_its_model_and_a_clip_under_its_rig() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let (image, shape) = studio.run_chain().await;
    let artefacts = &shape.result.as_ref().expect("a result").artefacts;
    let model = artefacts.iter().find(|a| a.role == "model").expect("a model artefact");

    // The rig takes the model of the shape job and gives a GLB and an FBX.
    let rig = studio.create("rig.generate", json!({ "model": model.path, "tries": 1 })).await;
    assert_eq!(rig.worker, "rig");
    assert_eq!(rig.parent.as_deref(), Some(shape.id.as_str()));
    assert_eq!(rig.creation.as_str(), image.id.as_str());
    let rig = studio.wait_for_state(&rig.id, JobState::Succeeded).await;
    let rig_result = rig.result.expect("a result");
    let rig_file = rig_result.artefacts.iter().find(|a| a.role == "rig").expect("a rig artefact");
    assert_eq!(rig_file.media_type, "model/gltf-binary");
    let fbx_file = rig_result.artefacts.iter().find(|a| a.role == "fbx").expect("an FBX artefact");
    assert_eq!(fbx_file.media_type, "application/octet-stream");

    // An animation with `download` joins the same creation, under the rig job.
    let clip = studio.create("animation.generate", animation_params(&rig_file.path, true)).await;
    assert_eq!(clip.worker, "animation");
    assert_eq!(clip.parent.as_deref(), Some(rig.id.as_str()));
    assert_eq!(clip.creation.as_str(), image.id.as_str());
    let clip = studio.wait_for_state(&clip.id, JobState::Succeeded).await;
    let clip_result = clip.result.expect("a result");
    let clip_file = clip_result
        .artefacts
        .iter()
        .find(|a| a.role == "animation")
        .expect("an animation artefact");
    assert_eq!(clip_file.media_type, "model/gltf-binary");
    let clip_fbx = clip_result.artefacts.iter().find(|a| a.role == "fbx").expect("an FBX artefact");
    assert_eq!(clip_fbx.media_type, "application/octet-stream");

    // The library holds the four jobs in order: picture, model, rig, clip.
    let creation: Creation = studio.get_json(&format!("/api/v1/creations/{}", image.id)).await;
    let ids: Vec<&str> = creation.jobs.iter().map(|job| job.id.as_str()).collect();
    assert_eq!(ids, [image.id.as_str(), shape.id.as_str(), rig.id.as_str(), clip.id.as_str()]);
}

#[tokio::test]
async fn an_animation_waits_for_the_users_word_before_it_downloads() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let [_image, _shape, rig] = run_to_rig(&studio).await;
    let rig_result = rig.result.as_ref().expect("a result");
    let rig_file = rig_result.artefacts.iter().find(|a| a.role == "rig").expect("a rig artefact");

    // Without `download`, the job fails because the model is not on disk yet.
    let first = studio.create("animation.generate", animation_params(&rig_file.path, false)).await;
    let failed = studio.wait_for_state(&first.id, JobState::Failed).await;
    let (code, _) = error_of(&failed);
    assert_eq!(code, ErrorCode::ModelMissing);
    assert!(failed.result.is_none());

    // With `download`, the same parameters succeed.
    let second = studio.create("animation.generate", animation_params(&rig_file.path, true)).await;
    let done = studio.wait_for_state(&second.id, JobState::Succeeded).await;
    assert!(done.result.is_some());

    // After that, a job without `download` succeeds too.
    let third = studio.create("animation.generate", animation_params(&rig_file.path, false)).await;
    let again = studio.wait_for_state(&third.id, JobState::Succeeded).await;
    assert!(again.result.is_some());

    // The failed job stays in the creation like any other job.
    let creation: Creation = studio.get_json(&format!("/api/v1/creations/{}", rig.creation)).await;
    let ids: Vec<&str> = creation.jobs.iter().map(|job| job.id.as_str()).collect();
    assert!(ids.contains(&failed.id.as_str()), "the failed job should be in the creation");
    assert!(ids.contains(&second.id.as_str()));
    assert!(ids.contains(&third.id.as_str()));
}

#[tokio::test]
async fn the_rig_and_fbx_files_are_served_by_the_control_plane() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let [_image, _shape, rig] = run_to_rig(&studio).await;
    let rig_result = rig.result.expect("a result");
    let rig_file = rig_result.artefacts.iter().find(|a| a.role == "rig").expect("a rig artefact");
    let fbx_file = rig_result.artefacts.iter().find(|a| a.role == "fbx").expect("an FBX artefact");

    let response = studio.get(&format!("/api/v1/files/{}", rig_file.path)).await;
    assert_eq!(response.status(), StatusCode::OK);
    let body = response.bytes().await.expect("a body");
    assert!(body.starts_with(b"glTF"), "not a GLB: {:?}", &body[..body.len().min(8)]);

    let response = studio.get(&format!("/api/v1/files/{}", fbx_file.path)).await;
    assert_eq!(response.status(), StatusCode::OK);
    let body = response.bytes().await.expect("a body");
    assert!(body.starts_with(b"; FBX"), "not an FBX: {:?}", &body[..body.len().min(8)]);
}

#[tokio::test]
async fn a_rig_or_a_clip_with_bad_parameters_fails_with_invalid_params() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let [_image, _shape, rig] = run_to_rig(&studio).await;
    let rig_result = rig.result.expect("a result");
    let rig_file = rig_result.artefacts.iter().find(|a| a.role == "rig").expect("a rig artefact");

    // The control plane does not open the files a job names: the worker refuses, and the job
    // that was created fails with what it said.
    let (status, body) = studio
        .try_create("rig.generate", json!({ "model": "jobs/no-such-file.glb", "tries": 1 }))
        .await;
    assert_eq!(status, StatusCode::CREATED, "the job is created: {body}");
    let job: Job = serde_json::from_value(body).expect("a job");
    let failed = studio.wait_for_state(&job.id, JobState::Failed).await;
    let (code, _) = error_of(&failed);
    assert_eq!(code, ErrorCode::InvalidParams);

    // An animation with an empty prompt.
    let (status, body) = studio
        .try_create(
            "animation.generate",
            json!({
                "rig": rig_file.path,
                "prompt": "",
                "tries": 1,
                "loop": false,
                "download": true,
            }),
        )
        .await;
    assert_eq!(status, StatusCode::CREATED, "the job is created: {body}");
    let job: Job = serde_json::from_value(body).expect("a job");
    let failed = studio.wait_for_state(&job.id, JobState::Failed).await;
    let (code, _) = error_of(&failed);
    assert_eq!(code, ErrorCode::InvalidParams);
}

/// Posts a job with steps (`then`) and returns the answer as it came.
async fn create_with_steps(studio: &Studio, task: &str, params: Value, then: Vec<Step>) -> Job {
    let response = studio
        .http
        .post(studio.url("/api/v1/jobs"))
        .json(&json!({ "task": task, "params": params, "then": then }))
        .send()
        .await
        .expect("request");
    let status = response.status();
    let body: Value = response.json().await.expect("a JSON body");
    assert_eq!(status, StatusCode::CREATED, "creating {task} with steps: {body}");
    serde_json::from_value(body).expect("a job")
}

#[tokio::test]
async fn chain_runs_from_a_picture_to_its_clips() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    let plan = vec![Step {
        task: "shape.generate".into(),
        params: json!({}),
        param: "image".into(),
        role: "image".into(),
        files: Vec::new(),
        then: vec![Step {
            task: "rig.generate".into(),
            params: json!({ "tries": 1, "model": "unirig" }),
            param: "model".into(),
            role: "model".into(),
            files: Vec::new(),
            then: vec![
                Step {
                    task: "animation.generate".into(),
                    params: json!({ "prompt": "a slow turntable", "tries": 1, "loop": false, "download": true }),
                    param: "rig".into(),
                    role: "rig".into(),
                    files: Vec::new(),
                    then: vec![],
                },
                Step {
                    task: "animation.generate".into(),
                    params: json!({ "prompt": "a fast spin", "tries": 1, "loop": false, "download": true }),
                    param: "rig".into(),
                    role: "rig".into(),
                    files: Vec::new(),
                    then: vec![],
                },
            ],
        }],
    }];

    let first = create_with_steps(&studio, "image.generate", image_params(), plan).await;
    // The first job lists its step in `then`.
    assert!(!first.then.is_empty(), "the first job should list its step in then");

    // Wait until the creation holds five jobs that all succeeded.
    let started = Instant::now();
    loop {
        let creation: Creation = studio.get_json(&format!("/api/v1/creations/{}", first.id)).await;
        if creation.jobs.len() == 5 && creation.jobs.iter().all(|j| j.state == JobState::Succeeded)
        {
            break;
        }
        assert!(started.elapsed() < PATIENCE, "the chain did not finish: {:?}", creation.jobs);
        tokio::time::sleep(Duration::from_millis(10)).await;
    }

    let creation: Creation = studio.get_json(&format!("/api/v1/creations/{}", first.id)).await;
    let jobs = &creation.jobs;
    assert_eq!(jobs.len(), 5);

    // Check the tasks.
    let tasks: Vec<&str> = jobs.iter().map(|j| j.task.as_str()).collect();
    assert_eq!(
        tasks,
        [
            "image.generate",
            "shape.generate",
            "rig.generate",
            "animation.generate",
            "animation.generate"
        ]
    );

    // Each job is made from the job before it; the two clips are both made from the rig.
    let parents: Vec<Option<&str>> = jobs.iter().map(|job| job.parent.as_deref()).collect();
    let id = |index: usize| Some(jobs[index].id.as_str());
    assert_eq!(parents, [None, id(0), id(1), id(2), id(2)]);

    // The shape job's `image` parameter is the path of the picture's `image` artefact.
    let image_artefact = &jobs[0].result.as_ref().expect("a result").artefacts[0];
    assert_eq!(jobs[1].params["image"], json!(image_artefact.path));
    let model_file = jobs[1]
        .result
        .as_ref()
        .unwrap()
        .artefacts
        .iter()
        .find(|artefact| artefact.role == "model")
        .unwrap();
    assert_eq!(jobs[2].params["source_model"], model_file.path);
    assert_eq!(jobs[2].params["model"], "unirig");
    let rig = worker_status(&studio.http, &studio.rig_url).await;
    assert_eq!(rig.job.unwrap().model.as_deref(), Some("unirig"));
}

#[tokio::test]
async fn a_chain_step_is_given_several_files_of_the_job_before() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    // A repaint after a generation takes the model and the cut-out picture of that generation.
    let plan = vec![Step {
        task: "shape.generate".into(),
        params: json!({ "reproject": false }),
        param: "image".into(),
        role: "image".into(),
        files: Vec::new(),
        then: vec![Step {
            task: "shape.repaint".into(),
            params: json!({ "model": "mv-adapter", "reproject": true }),
            param: "source_model".into(),
            role: "model".into(),
            files: vec![StepFile { param: "source_picture".into(), role: "cut_out".into() }],
            then: vec![],
        }],
    }];
    let first = create_with_steps(&studio, "image.generate", image_params(), plan).await;

    // The repaint may stop for want of its painter's files: what matters here is what it was given.
    let started = Instant::now();
    let jobs = loop {
        let creation: Creation = studio.get_json(&format!("/api/v1/creations/{}", first.id)).await;
        if creation.jobs.len() == 3 && creation.jobs.iter().all(|job| job.ended_at.is_some()) {
            break creation.jobs;
        }
        assert!(started.elapsed() < PATIENCE, "the chain did not finish: {:?}", creation.jobs);
        tokio::time::sleep(Duration::from_millis(10)).await;
    };
    let file = |role: &str| {
        let result = jobs[1].result.as_ref().expect("the generation succeeded");
        result.artefacts.iter().find(|artefact| artefact.role == role).unwrap().path.clone()
    };
    assert_eq!(jobs[2].task, "shape.repaint");
    assert_eq!(jobs[2].parent.as_deref(), Some(jobs[1].id.as_str()));
    assert_eq!(jobs[2].params["source_model"], json!(file("model")));
    assert_eq!(jobs[2].params["source_picture"], json!(file("cut_out")));
    assert_eq!(jobs[2].params["model"], "mv-adapter");
}

/// The jobs of `creation` once there are `count` of them and all have ended.
async fn ended_creation(studio: &Studio, creation: &str, count: usize) -> Vec<Job> {
    let started = Instant::now();
    loop {
        let found: Creation = studio.get_json(&format!("/api/v1/creations/{creation}")).await;
        if found.jobs.len() == count && found.jobs.iter().all(|job| job.ended_at.is_some()) {
            return found.jobs;
        }
        assert!(started.elapsed() < PATIENCE, "the chain did not finish: {:?}", found.jobs);
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
}

fn file_of(job: &Job, role: &str) -> String {
    let result = job.result.as_ref().expect("a result");
    result.artefacts.iter().find(|artefact| artefact.role == role).expect(role).path.clone()
}

#[tokio::test]
async fn a_head_topology_study_runs_its_three_jobs_and_builds_again_without_drawing() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let (image, shape) = studio.run_chain().await;
    let model = file_of(&shape, "model");
    let model_bytes = std::fs::read(studio.data_dir.path().join(&model)).expect("the model");

    // As the interface asks for it: the preparation, then the drawings and the build, each given
    // the bundle of the job before. The drawings take the image model the user chose.
    let build = Step {
        task: "shape.topology_build".into(),
        params: json!({}),
        param: "topology".into(),
        role: "topology".into(),
        files: Vec::new(),
        then: vec![],
    };
    let drawings = Step {
        task: "image.topology".into(),
        params: json!({ "model": "flux-2-klein-4b" }),
        param: "topology".into(),
        role: "topology".into(),
        files: Vec::new(),
        then: vec![build],
    };
    let prepare = create_with_steps(
        &studio,
        "shape.topology_prepare",
        json!({ "model": model }),
        vec![drawings],
    )
    .await;
    // The study joins the creation of the model it studies, under that model.
    assert_eq!(prepare.creation, image.creation);
    assert_eq!(prepare.parent.as_deref(), Some(shape.id.as_str()));

    let jobs = ended_creation(&studio, &image.creation, 5).await;
    let tasks: Vec<&str> = jobs.iter().map(|job| job.task.as_str()).collect();
    assert_eq!(
        tasks,
        [
            "image.generate",
            "shape.generate",
            "shape.topology_prepare",
            "image.topology",
            "shape.topology_build"
        ]
    );
    assert!(jobs.iter().all(|job| job.state == JobState::Succeeded), "{jobs:?}");
    let (drawn, built) = (&jobs[3], &jobs[4]);
    assert_eq!(drawn.parent.as_deref(), Some(jobs[2].id.as_str()));
    assert_eq!(drawn.params["topology"], json!(file_of(&jobs[2], "topology")));
    assert_eq!(drawn.params["model"], "flux-2-klein-4b");
    assert_eq!(built.parent.as_deref(), Some(drawn.id.as_str()));
    let bundle = file_of(drawn, "topology");
    assert_eq!(built.params["topology"], json!(bundle));
    let report: Value =
        studio.get_json(&format!("/api/v1/files/{}", file_of(built, "topology_report"))).await;
    assert_eq!(report["format"], "glaise3d.topology-report/1");
    assert_eq!(report["model"], json!(model));
    assert_eq!(report["valid"], true);
    let obj = studio.get(&format!("/api/v1/files/{}", file_of(built, "topology_mesh"))).await;
    assert_eq!(obj.status(), StatusCode::OK);

    // A correction: the same bundle with the left eye switched off. It joins the study, under
    // the drawings, and runs on the CPU with no new drawing.
    let mut rings: Vec<Value> = report["rings"].as_array().expect("rings").clone();
    for ring in &mut rings {
        let ring = ring.as_object_mut().expect("a ring");
        ring.remove("confidence");
        ring.remove("loops");
    }
    rings[0]["disabled"] = json!(true);
    let again =
        studio.create("shape.topology_build", json!({ "topology": bundle, "rings": rings })).await;
    assert_eq!(again.parent.as_deref(), Some(drawn.id.as_str()));
    let again = studio.wait_for_state(&again.id, JobState::Succeeded).await;
    let corrected: Value =
        studio.get_json(&format!("/api/v1/files/{}", file_of(&again, "topology_report"))).await;
    assert_eq!(corrected["rings"][0]["loops"], 0);
    assert_eq!(studio.jobs().await.iter().filter(|job| job.task == "image.topology").count(), 1);

    // A window out of the model gives no mesh, but a report that says where, with the windows.
    rings[1]["centre"] = json!([1020, 465]);
    let refused =
        studio.create("shape.topology_build", json!({ "topology": bundle, "rings": rings })).await;
    let refused = studio.wait_for_state(&refused.id, JobState::Succeeded).await;
    let report: Value =
        studio.get_json(&format!("/api/v1/files/{}", file_of(&refused, "topology_report"))).await;
    let message = report["refusal"].as_str().expect("a refusal");
    assert!(message.contains("view 6") && message.contains("right eye"), "{message}");
    assert_eq!(report["rings"][1]["centre"], json!([1020.0, 465.0]));

    // The model of the library is never touched.
    let after = std::fs::read(studio.data_dir.path().join(&model)).expect("the model");
    assert_eq!(after, model_bytes);
}

#[tokio::test]
async fn an_unknown_model_choice_fails_a_chain_step_before_it_reaches_the_worker() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;
    let plan = vec![Step {
        task: "shape.generate".into(),
        params: json!({ "model": "unknown" }),
        param: "image".into(),
        role: "image".into(),
        files: Vec::new(),
        then: vec![],
    }];
    let first = create_with_steps(&studio, "image.generate", image_params(), plan).await;
    let started = Instant::now();
    let child = loop {
        let creation: Creation = studio.get_json(&format!("/api/v1/creations/{}", first.id)).await;
        if let Some(child) = creation.jobs.into_iter().find(|job| job.task == "shape.generate") {
            break child;
        }
        assert!(started.elapsed() < PATIENCE, "the failed step was never recorded");
        tokio::time::sleep(Duration::from_millis(10)).await;
    };
    assert_eq!(child.state, JobState::Failed);
    let (code, message) = error_of(&child);
    assert_eq!(code, ErrorCode::InvalidParams);
    assert!(message.contains("pixal3d"));
    assert!(worker_status(&studio.http, &studio.shape_url).await.job.is_none());
}

#[tokio::test]
async fn chain_stops_when_its_first_job_is_cancelled() {
    let studio = Studio::start(SLOW, TEST_BUDGET).await;

    let plan = vec![Step {
        task: "shape.generate".into(),
        params: json!({}),
        param: "image".into(),
        role: "image".into(),
        files: Vec::new(),
        then: vec![],
    }];

    let first = create_with_steps(&studio, "image.generate", image_params(), plan).await;
    let (status, _) = studio.cancel(&first.id).await;
    assert_eq!(status, StatusCode::OK);
    studio.wait_for_end(&first.id).await;

    // No job whose parent is that job exists.
    let jobs = studio.jobs().await;
    let children: Vec<&Job> =
        jobs.iter().filter(|j| j.parent.as_deref() == Some(first.id.as_str())).collect();
    assert!(children.is_empty(), "no job should be created after cancellation: {children:?}");
}

#[tokio::test]
async fn chain_records_a_step_without_its_file_as_failed() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    let plan = vec![Step {
        task: "rig.generate".into(),
        params: json!({ "tries": 1 }),
        param: "model".into(),
        role: "model".into(),
        files: Vec::new(),
        then: vec![],
    }];

    let first = create_with_steps(&studio, "image.generate", image_params(), plan).await;

    // Wait until a job with that parent exists.
    let started = Instant::now();
    let child;
    loop {
        let jobs = studio.jobs().await;
        if let Some(found) =
            jobs.into_iter().find(|j| j.parent.as_deref() == Some(first.id.as_str()))
        {
            child = found;
            break;
        }
        assert!(started.elapsed() < PATIENCE, "the failed step was never recorded");
        tokio::time::sleep(Duration::from_millis(10)).await;
    }

    assert_eq!(child.state, JobState::Failed);
    let (code, _) = error_of(&child);
    assert_eq!(code, ErrorCode::InvalidParams);
    assert_eq!(child.worker, "glaise");
    assert_eq!(child.creation, first.creation);
}

#[tokio::test]
async fn chain_refuses_a_plan_with_an_unknown_task() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    let before = studio.jobs().await.len();

    let plan = vec![Step {
        task: "nobody.offers".into(),
        params: json!({}),
        param: "image".into(),
        role: "image".into(),
        files: Vec::new(),
        then: vec![],
    }];

    let response = studio
        .http
        .post(studio.url("/api/v1/jobs"))
        .json(&json!({ "task": "image.generate", "params": image_params(), "then": plan }))
        .send()
        .await
        .expect("request");
    assert_eq!(response.status(), StatusCode::BAD_REQUEST);
    let error: ApiError = response.json().await.expect("an API error");
    assert_eq!(error.error.code, ErrorCode::InvalidParams);

    // No job was created.
    assert_eq!(studio.jobs().await.len(), before);
}

#[tokio::test]
async fn chain_refuses_a_plan_that_is_too_long() {
    let studio = Studio::start(FAST, TEST_BUDGET).await;

    // 33 flat steps of an existing task.
    let steps: Vec<Step> = (0..33)
        .map(|_| Step {
            task: "shape.generate".into(),
            params: json!({}),
            param: "image".into(),
            role: "image".into(),
            files: Vec::new(),
            then: vec![],
        })
        .collect();

    let response = studio
        .http
        .post(studio.url("/api/v1/jobs"))
        .json(&json!({ "task": "image.generate", "params": image_params(), "then": steps }))
        .send()
        .await
        .expect("request");
    assert_eq!(response.status(), StatusCode::BAD_REQUEST);
}

#[tokio::test]
async fn the_detected_budget_can_be_replaced_and_the_choice_survives_restart() {
    let mut studio = Studio::start(FAST, None).await;
    let initial = studio.system().await;
    let hardware = initial.hardware.expect("detected hardware");
    assert_eq!(hardware.gpu.as_deref(), Some("Simulated GPU"));
    assert_eq!(hardware.vram_total_mb, Some(glaise_mock_worker::DEFAULT_VRAM_MB));
    assert_eq!(initial.budget_origin, Some(BudgetOrigin::Detected));
    assert_eq!(initial.budget.unwrap().vram_mb, glaise_mock_worker::DEFAULT_VRAM_MB - 1024);
    // The RAM is simulated with the card: the figures do not depend on the machine of the test.
    assert_eq!(hardware.ram_total_mb, Some(65_536));
    // A tenth is kept for the system, whatever the workers hold at the time of the detection.
    assert_eq!(initial.budget.unwrap().ram_mb, 65_536 - 6_553);

    let choice = MemoryNeed { vram_mb: 12_345, ram_mb: 67_890 };
    let chosen = studio.choose_budget(Some(choice)).await;
    assert_eq!(chosen.budget_origin, Some(BudgetOrigin::Chosen));
    assert_eq!(chosen.budget, Some(choice));

    studio.stop_plane().await;
    studio.start_plane(TEST_BUDGET).await;
    assert_eq!(studio.system().await.budget, Some(choice));
    let configured = studio.choose_budget(None).await;
    assert_eq!(configured.budget_origin, Some(BudgetOrigin::Configured));

    studio.stop_plane().await;
    studio.start_plane(None).await;
    assert_eq!(studio.system().await.budget_origin, Some(BudgetOrigin::Detected));
    studio.choose_budget(Some(choice)).await;
    let detected = studio.choose_budget(None).await;
    assert_eq!(detected.budget_origin, Some(BudgetOrigin::Detected));
}

#[tokio::test]
async fn managing_a_worker_that_does_not_answer_is_a_documented_503() {
    // A control plane whose only worker was never reached: nothing listens on its address.
    let data_dir = TempDir::new().expect("temporary data directory");
    let silent = TcpListener::bind("127.0.0.1:0").await.expect("reserve an address");
    let silent_url = format!("http://{}", silent.local_addr().expect("an address"));
    drop(silent);
    let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind the control plane");
    let address = listener.local_addr().expect("control plane address");
    let config = ServeConfig {
        listen: address,
        data_dir: data_dir.path().to_path_buf(),
        workers: vec![WorkerAddress { name: "image".into(), url: silent_url }],
        ui_dir: None,
        prototype_library: None,
        vram_budget_mb: Some(16_000),
        ram_budget_mb: Some(64_000),
        poll_ms: 20,
        worker_grace_s: 1,
        access_token: None,
        published_address: None,
        hugging_face_token: None,
        allowed_hosts: Vec::new(),
    };
    let app = App::new(config).expect("start the control plane");
    let (_stop, stopped) = oneshot::channel::<()>();
    tokio::spawn(serve(app, listener, async move {
        let _ = stopped.await;
    }));

    let url = format!("http://{address}/api/v1/workers/image/unload");
    let response = reqwest::Client::new().post(url).send().await.expect("request");
    assert_eq!(response.status(), StatusCode::SERVICE_UNAVAILABLE);
    let error: ApiError = response.json().await.expect("an API error");
    assert_eq!(error.error.code, ErrorCode::WorkerUnavailable);

    // The status is in the published description of the route, with its body.
    let document: Value = serde_json::from_str(&glaise_server::api::openapi_json()).unwrap();
    for (path, method) in [
        ("/api/v1/workers/{name}/park", "post"),
        ("/api/v1/workers/{name}/unload", "post"),
        ("/api/v1/models/{id}/download", "post"),
        ("/api/v1/models/{id}/files", "delete"),
    ] {
        let responses = &document["paths"][path][method]["responses"];
        for status in ["500", "503", "4XX", "5XX"] {
            let body = &responses[status]["content"]["application/json"]["schema"]["$ref"];
            assert_eq!(body, "#/components/schemas/ApiError", "{method} {path} {status}");
        }
    }
    let budget = &document["paths"]["/api/v1/system/budget"]["put"]["responses"]["500"];
    let body = &budget["content"]["application/json"]["schema"]["$ref"];
    assert_eq!(body, "#/components/schemas/ApiError", "put /api/v1/system/budget 500");
}

#[tokio::test]
async fn a_user_can_park_and_unload_an_idle_worker() {
    let studio = Studio::start(SLOW, TEST_BUDGET).await;
    let job = studio.create("image.generate", image_params()).await;
    studio.wait_for_state(&job.id, JobState::Running).await;

    for action in ["park", "unload"] {
        let (status, body) =
            studio.manage(reqwest::Method::POST, &format!("/api/v1/workers/image/{action}")).await;
        assert_eq!(status, StatusCode::CONFLICT, "{body}");
        assert_eq!(body["error"]["code"], "busy");
    }
    studio.wait_for_state(&job.id, JobState::Succeeded).await;
    for (action, placement) in [("park", Placement::Ram), ("unload", Placement::None)] {
        let (status, body) =
            studio.manage(reqwest::Method::POST, &format!("/api/v1/workers/image/{action}")).await;
        assert_eq!(status, StatusCode::OK, "{body}");
        let worker: WorkerInfo = serde_json::from_value(body).unwrap();
        assert_eq!(worker.status.unwrap().model.placement, placement);
        assert_eq!(placement_of(&studio.system().await, "image"), placement);
    }
    for path in ["/api/v1/workers/unknown/park", "/api/v1/models/unknown/download"] {
        assert_eq!(studio.manage(reqwest::Method::POST, path).await.0, StatusCode::NOT_FOUND);
    }
}

#[tokio::test]
async fn downloading_queues_work_and_deleting_unloads_the_model() {
    let studio = Studio::start(0.35, TEST_BUDGET).await;
    let [_, _, rig] = run_to_rig(&studio).await;
    let rig_path = &rig
        .result
        .as_ref()
        .unwrap()
        .artefacts
        .iter()
        .find(|artefact| artefact.role == "rig")
        .unwrap()
        .path;
    let animation = worker_status(&studio.http, &studio.animation_url).await;
    assert_eq!(animation.files[0].state, FilesState::Missing);

    let download = "/api/v1/models/unimate/download";
    let delete = "/api/v1/models/unimate/files";
    let (status, body) = studio.manage(reqwest::Method::POST, download).await;
    assert_eq!(status, StatusCode::ACCEPTED, "{body}");
    let worker: WorkerInfo = serde_json::from_value(body).unwrap();
    let status = worker.status.unwrap();
    let fetch = status.job.unwrap();
    assert_eq!(fetch.kind, WorkerJobKind::Fetch);
    assert_eq!(fetch.model.as_deref(), Some("unimate"));
    assert_ne!(fetch.id, rig.id);
    assert_eq!(status.model.placement, Placement::None);
    let clip = studio.create("animation.generate", animation_params(rig_path, false)).await;
    assert_eq!(studio.job(&clip.id).await.state, JobState::Queued);
    for (method, path) in [
        (reqwest::Method::POST, download),
        (reqwest::Method::DELETE, delete),
        (reqwest::Method::POST, "/api/v1/workers/animation/park"),
        (reqwest::Method::POST, "/api/v1/workers/animation/unload"),
    ] {
        assert_eq!(studio.manage(method, path).await.0, StatusCode::CONFLICT);
    }

    studio.wait_for_state(&clip.id, JobState::Succeeded).await;
    let animation = worker_status(&studio.http, &studio.animation_url).await;
    assert_eq!(animation.files[0].state, FilesState::Complete);
    assert!(animation.files[0].disk_mb > 0);
    assert_eq!(animation.model.placement, Placement::Gpu);
    assert_eq!(studio.jobs().await.len(), 4);

    let (status, body) = studio.manage(reqwest::Method::DELETE, delete).await;
    assert_eq!(status, StatusCode::OK, "{body}");
    let worker: WorkerInfo = serde_json::from_value(body).unwrap();
    let status = worker.status.unwrap();
    assert_eq!(status.model.placement, Placement::None);
    assert_eq!(status.files[0].state, FilesState::Missing);
}
