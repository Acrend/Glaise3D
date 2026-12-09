//! The state of the worker (where the model is, which job is running) and the job lifecycle.
//!
//! One job runs at a time. A job is a tokio task that walks through its stages, publishes its
//! progress in the shared state and checks for cancellation between steps. The lock is never held
//! across an `await`.

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};
use std::time::{Duration, Instant};

use glaise_core::model::{model_param, select_model};
use glaise_protocol::common::{ErrorCode, ErrorInfo, Measure, Progress, TaskResult, TimestampMs};
use glaise_protocol::worker::{
    Accepted, Ack, ConfigRequest, DeleteFilesRequest, FetchRequest, FilesState, GpuReport,
    LoadRequest, MemoryReport, ModelDescriptor, ModelFiles, ModelStatus, Placement, RunRequest,
    WorkerJob, WorkerJobKind, WorkerJobState, WorkerManifest, WorkerStatus,
};
use serde_json::Value;

use crate::Config;
use crate::error::ApiError;
use crate::files;
use crate::profile::Profile;
use crate::tasks::{Output, SimulatedFailure, Stage, TaskParams, safe_relative};

/// Name of the stage that brings the model to the GPU.
const LOADING: &str = "loading";
/// Resident memory of the bare worker process, as the simulated report shows it when idle.
const BASE_RAM_MB: u32 = 300;
/// Parking a model takes this long at speed 1.
const PARK_SECONDS: f64 = 4.0;

/// Why a job stopped before its end.
enum Stop {
    Cancelled,
    Failed(ErrorInfo),
}

struct Inner {
    model: ModelStatus,
    parking: bool,
    job: Option<WorkerJob>,
    /// Stored for the control plane's benefit; a mock has nothing to enforce.
    budgets: ConfigRequest,
}

impl Inner {
    fn placement_for(&self, model: &str) -> Placement {
        if self.model.id.as_deref() == Some(model) { self.model.placement } else { Placement::None }
    }

    fn drop_model(&mut self) {
        self.model = ModelStatus { id: None, placement: Placement::None };
    }
}

pub struct Shared {
    profile: Profile,
    data_dir: PathBuf,
    speed: f32,
    vram_total_mb: u32,
    cancel: AtomicBool,
    inner: Mutex<Inner>,
}

impl Shared {
    pub fn new(config: &Config) -> Arc<Self> {
        Arc::new(Self {
            profile: Profile::new(config.profile),
            data_dir: config.data_dir.clone(),
            speed: config.speed,
            vram_total_mb: config.vram_total_mb,
            cancel: AtomicBool::new(false),
            inner: Mutex::new(Inner {
                model: ModelStatus { id: None, placement: Placement::None },
                parking: false,
                job: None,
                budgets: ConfigRequest::default(),
            }),
        })
    }

    pub fn manifest(&self) -> &WorkerManifest {
        &self.profile.manifest
    }

    fn lock(&self) -> MutexGuard<'_, Inner> {
        // A panic while holding the lock cannot leave the data half-written in a way that matters.
        self.inner.lock().unwrap_or_else(PoisonError::into_inner)
    }

    pub fn status(&self) -> WorkerStatus {
        let inner = self.lock();
        let model = inner.model.id.as_deref().and_then(|id| self.profile.model(Some(id)));
        let (vram, ram) = match (inner.model.placement, model) {
            (Placement::Gpu, Some(model)) => (model.memory.vram_mb, model.memory.ram_mb),
            (Placement::Ram, Some(model)) => (0, model.parked_ram_mb),
            _ => (0, BASE_RAM_MB),
        };
        WorkerStatus {
            name: self.profile.manifest.name.clone(),
            busy: is_busy(&inner),
            model: inner.model.clone(),
            job: inner.job.clone(),
            memory: Some(MemoryReport {
                vram_used_mb: vram,
                ram_used_mb: ram,
                gpu: Some(GpuReport {
                    name: "Simulated GPU".into(),
                    vram_total_mb: self.vram_total_mb,
                    vram_free_mb: self.vram_total_mb.saturating_sub(vram),
                }),
            }),
            files: self
                .profile
                .manifest
                .models
                .iter()
                .filter_map(|model| {
                    let size = model.download_mb?;
                    let (state, disk_mb) = if files::complete(&self.data_dir, &model.id) {
                        (FilesState::Complete, size)
                    } else {
                        (FilesState::Missing, 0)
                    };
                    Some(ModelFiles { model: model.id.clone(), state, disk_mb })
                })
                .collect(),
            // The simulated files share nothing: the total is left to the interface.
            files_disk_mb: None,
        }
    }

    pub fn start_run(self: &Arc<Self>, request: RunRequest) -> Result<Accepted, ApiError> {
        let Some(task) = self.profile.manifest.tasks.iter().find(|t| t.name == request.task) else {
            return Err(ApiError::invalid_params(format!("unknown task `{}`", request.task)));
        };
        let mut raw = request.params;
        let choice = model_param(task, &raw);
        let explicit = request.model.map(Value::String);
        if let (Some(choice), Some(explicit)) = (choice, &explicit)
            && choice != explicit
        {
            return Err(ApiError::invalid_params("`model` and `params.model` must agree"));
        }
        let model = select_model(task, explicit.as_ref().or(choice))
            .map_err(|error| ApiError::invalid_params(error.to_string()))?
            .map(str::to_owned);
        if choice.is_some() {
            raw.as_object_mut().expect("choice is a member of params").remove("model");
        }
        let output_dir = safe_relative(&request.output_dir)
            .map_err(|e| ApiError::invalid_params(format!("`output_dir`: {e}")))?;
        let params = TaskParams::parse(&request.task, &raw, &self.data_dir, model.as_deref())
            .map_err(ApiError::invalid_params)?;
        let refusal = params.refusal(&self.data_dir);

        let mut stages = Vec::new();
        {
            let mut inner = self.lock();
            // A refused job loads nothing: it is accepted, then fails at once.
            if refusal.is_none() {
                // A worker without a model has nothing to load.
                if let Some(model) = &model {
                    stages.extend(loading_stage(inner.placement_for(model)));
                }
                stages.extend(params.stages());
            }
            self.begin(&mut inner, &request.job_id, WorkerJobKind::Run, model, &stages)?;
        }
        if let Some(error) = refusal {
            self.finish(Err(Stop::Failed(error)));
            return Ok(Accepted { job_id: request.job_id });
        }
        let speed = match params.simulate_seconds() {
            // The request chose the length of the whole job, loading included.
            Some(seconds) => seconds * 1000.0 / total_millis(&stages) as f64,
            None => f64::from(self.speed),
        };
        let job = self.clone();
        tokio::spawn(async move {
            let started = Instant::now();
            let outcome = match job.walk(&stages, speed, params.simulate_failure()).await {
                Ok(()) => job.write_outputs(params, output_dir, started).await,
                Err(stop) => Err(stop),
            };
            job.finish(outcome);
        });
        Ok(Accepted { job_id: request.job_id })
    }

    pub fn start_load(self: &Arc<Self>, request: LoadRequest) -> Result<Accepted, ApiError> {
        let model = self.known_model(request.model.as_deref())?.id.clone();
        let mut stages = Vec::new();
        {
            let mut inner = self.lock();
            stages.extend(loading_stage(inner.placement_for(&model)));
            self.begin(&mut inner, &request.job_id, WorkerJobKind::Load, Some(model), &stages)?;
        }
        let job = self.clone();
        tokio::spawn(async move {
            let outcome =
                job.walk(&stages, f64::from(job.speed), None).await.map(|()| TaskResult::default());
            job.finish(outcome);
        });
        Ok(Accepted { job_id: request.job_id })
    }

    pub fn start_fetch(self: &Arc<Self>, request: FetchRequest) -> Result<Accepted, ApiError> {
        let model = self.managed_model(request.model.as_deref())?.id.clone();
        let stages = [Stage {
            name: "downloading",
            label: "Downloading the model",
            steps: 10,
            millis: 2400,
        }];
        self.begin(
            &mut self.lock(),
            &request.job_id,
            WorkerJobKind::Fetch,
            Some(model.clone()),
            &stages,
        )?;
        let job = self.clone();
        tokio::spawn(async move {
            let outcome = job.walk(&stages, f64::from(job.speed), None).await.and_then(|()| {
                files::set_complete(&job.data_dir, &model, true)
                    .map(|()| TaskResult::default())
                    .map_err(|error| internal(format!("cannot record model files: {error}")))
            });
            job.finish(outcome);
        });
        Ok(Accepted { job_id: request.job_id })
    }

    pub fn delete_files(&self, request: DeleteFilesRequest) -> Result<Ack, ApiError> {
        let model = self.managed_model(request.model.as_deref())?;
        let inner = self.lock();
        refuse_if_busy(&inner)?;
        if inner.model.id.as_deref() == Some(&model.id) {
            return Err(ApiError::conflict("unload the model before deleting its files"));
        }
        files::set_complete(&self.data_dir, &model.id, false)
            .map_err(|error| ApiError::internal(format!("cannot delete model files: {error}")))?;
        Ok(Ack {})
    }

    fn managed_model(&self, id: Option<&str>) -> Result<&ModelDescriptor, ApiError> {
        let model = self.known_model(id)?;
        if model.download_mb.is_none() {
            return Err(ApiError::invalid_params(format!(
                "this worker does not manage files for `{}`",
                model.id
            )));
        }
        Ok(model)
    }

    /// The model named by `id`, or the worker's default.
    fn known_model(&self, id: Option<&str>) -> Result<&ModelDescriptor, ApiError> {
        self.profile.model(id).ok_or_else(|| {
            let ids =
                self.profile.manifest.models.iter().map(|m| m.id.as_str()).collect::<Vec<_>>();
            let offered = if ids.is_empty() { "none".into() } else { ids.join(", ") };
            ApiError::invalid_params(format!("unknown model {id:?}; models on offer: {offered}"))
        })
    }

    /// Ask the running job to stop at its next step. Cancelling when nothing runs is harmless,
    /// because a job may well finish between the control plane's decision and its request.
    pub fn cancel(&self) -> Ack {
        if self.lock().job.as_ref().is_some_and(|job| !job.state.is_finished()) {
            self.cancel.store(true, Ordering::SeqCst);
        }
        Ack {}
    }

    pub async fn park(&self) -> Result<Ack, ApiError> {
        {
            let mut inner = self.lock();
            refuse_if_busy(&inner)?;
            if inner.model.placement != Placement::Gpu {
                return Ok(Ack {});
            }
            inner.parking = true;
        }
        let parking = Parking(self);
        tokio::time::sleep(Duration::from_secs_f64(PARK_SECONDS * f64::from(self.speed))).await;
        self.lock().model.placement = Placement::Ram;
        drop(parking);
        Ok(Ack {})
    }

    pub fn unload(&self) -> Result<Ack, ApiError> {
        let mut inner = self.lock();
        refuse_if_busy(&inner)?;
        inner.drop_model();
        Ok(Ack {})
    }

    pub fn configure(&self, request: ConfigRequest) -> Ack {
        let mut inner = self.lock();
        let budgets = &mut inner.budgets;
        budgets.vram_budget_mb = request.vram_budget_mb.or(budgets.vram_budget_mb);
        budgets.ram_budget_mb = request.ram_budget_mb.or(budgets.ram_budget_mb);
        Ack {}
    }

    /// Record a new running job, or refuse because one is already running.
    fn begin(
        &self,
        inner: &mut Inner,
        id: &str,
        kind: WorkerJobKind,
        model: Option<String>,
        stages: &[Stage],
    ) -> Result<(), ApiError> {
        refuse_if_busy(inner)?;
        self.cancel.store(false, Ordering::SeqCst);
        let first = stages.first();
        if first.is_some_and(|stage| stage.name == LOADING) && inner.model.id != model {
            inner.drop_model();
        }
        inner.job = Some(WorkerJob {
            id: id.to_owned(),
            kind,
            model,
            state: WorkerJobState::Running,
            progress: Progress {
                stage: first.map_or(LOADING, |s| s.name).to_owned(),
                label: first.map_or("Starting", |s| s.label).to_owned(),
                ..Progress::default()
            },
            result: None,
            error: None,
            started_at: TimestampMs::now(),
            ended_at: None,
        });
        Ok(())
    }

    /// Play the stages: sleep for each step, publish progress, honour cancellation and the
    /// simulated failure. The fraction is the share of the total simulated time that has passed,
    /// so it can only grow. `speed` multiplies the durations of the stages.
    async fn walk(
        &self,
        stages: &[Stage],
        speed: f64,
        failure: Option<SimulatedFailure>,
    ) -> Result<(), Stop> {
        let total = total_millis(stages);
        let mut elapsed = 0.0_f64;
        for stage in stages {
            let ticks = stage.steps.max(1);
            let tick_ms = stage.millis as f64 / f64::from(ticks);
            for tick in 1..=ticks {
                if self.cancel.load(Ordering::SeqCst) {
                    return Err(Stop::Cancelled);
                }
                tokio::time::sleep(Duration::from_secs_f64(tick_ms * speed / 1000.0)).await;
                elapsed += tick_ms;
                let fraction = (elapsed / total as f64).min(1.0) as f32;
                self.publish(Progress {
                    stage: stage.name.to_owned(),
                    label: stage.label.to_owned(),
                    step: if stage.steps == 0 { 0 } else { tick },
                    total: stage.steps,
                    fraction,
                });
                if let Some(failure) = failure.filter(|_| fraction >= 0.5) {
                    return Err(Stop::Failed(ErrorInfo::new(
                        failure.error_code(),
                        format!("simulated failure ({failure:?}) halfway through the job"),
                    )));
                }
            }
            if stage.name == LOADING {
                self.finish_loading()?;
            }
        }
        if self.cancel.load(Ordering::SeqCst) {
            return Err(Stop::Cancelled);
        }
        Ok(())
    }

    fn finish_loading(&self) -> Result<(), Stop> {
        let model = self
            .lock()
            .job
            .as_ref()
            .and_then(|job| job.model.clone())
            .ok_or_else(|| internal("loading job has no model".into()))?;
        let has_files =
            self.profile.model(Some(&model)).is_some_and(|model| model.download_mb.is_some());
        if has_files && !files::starts_absent(&model) {
            files::set_complete(&self.data_dir, &model, true)
                .map_err(|error| internal(format!("cannot record model files: {error}")))?;
        }
        self.lock().model = ModelStatus { id: Some(model), placement: Placement::Gpu };
        Ok(())
    }

    fn publish(&self, progress: Progress) {
        if let Some(job) = self.lock().job.as_mut() {
            job.progress = progress;
        }
    }

    /// Write the task's files and build its result.
    async fn write_outputs(
        &self,
        params: TaskParams,
        output_dir: PathBuf,
        started: Instant,
    ) -> Result<TaskResult, Stop> {
        let data_dir: PathBuf = self.data_dir.clone();
        let written =
            tokio::task::spawn_blocking(move || write(&params, &data_dir, &output_dir)).await;
        let Output { artefacts, metadata } = match written {
            Ok(Ok(output)) => output,
            Ok(Err(e)) => return Err(internal(format!("cannot write the result: {e}"))),
            Err(e) => return Err(internal(format!("writing the result failed: {e}"))),
        };
        let need = self
            .lock()
            .job
            .as_ref()
            .and_then(|job| job.model.as_deref())
            .and_then(|id| self.profile.model(Some(id)))
            .map(|model| model.memory)
            .unwrap_or_default();
        Ok(TaskResult {
            artefacts,
            metadata,
            measure: Some(Measure {
                duration_ms: started.elapsed().as_millis() as u64,
                vram_peak_mb: need.vram_mb,
                ram_peak_mb: need.ram_mb,
            }),
        })
    }

    /// Close the current job. Afterwards the worker is idle and the model stays where it is,
    /// except after a simulated out-of-memory, which loses it like a real one would.
    fn finish(&self, outcome: Result<TaskResult, Stop>) {
        let mut inner = self.lock();
        let mut lost_model = false;
        if let Some(job) = inner.job.as_mut() {
            job.ended_at = Some(TimestampMs::now());
            match outcome {
                Ok(result) => {
                    job.state = WorkerJobState::Succeeded;
                    job.progress.fraction = 1.0;
                    job.result = Some(result);
                }
                Err(Stop::Cancelled) => job.state = WorkerJobState::Cancelled,
                Err(Stop::Failed(error)) => {
                    lost_model = error.code == ErrorCode::OutOfMemory;
                    job.state = WorkerJobState::Failed;
                    job.error = Some(error);
                }
            }
        }
        if lost_model {
            inner.drop_model();
        }
    }
}

fn write(params: &TaskParams, data_dir: &Path, output_dir: &Path) -> std::io::Result<Output> {
    params.write_outputs(data_dir, output_dir)
}

fn internal(message: String) -> Stop {
    Stop::Failed(ErrorInfo::new(ErrorCode::Internal, message))
}

// Release the reservation even if the request handler is cancelled while waiting.
struct Parking<'a>(&'a Shared);

impl Drop for Parking<'_> {
    fn drop(&mut self) {
        self.0.lock().parking = false;
    }
}

fn is_busy(inner: &Inner) -> bool {
    inner.parking || inner.job.as_ref().is_some_and(|j| j.state == WorkerJobState::Running)
}

fn refuse_if_busy(inner: &Inner) -> Result<(), ApiError> {
    if is_busy(inner) {
        Err(ApiError::conflict("the worker is busy with another job"))
    } else {
        Ok(())
    }
}

/// How long the stages last at speed 1, never 0 so that it can divide.
fn total_millis(stages: &[Stage]) -> u64 {
    stages.iter().map(|s| s.millis).sum::<u64>().max(1)
}

/// The extra first stage a job pays when the model is not on the GPU: long from nothing, short
/// from RAM.
fn loading_stage(placement: Placement) -> Option<Stage> {
    let (millis, steps) = match placement {
        Placement::Gpu => return None,
        Placement::Ram => (1000, 4),
        Placement::None => (4000, 8),
    };
    Some(Stage { name: LOADING, label: "Loading the model", steps, millis })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{DEFAULT_VRAM_MB, ProfileKind};
    use glaise_protocol::worker::CommercialUse;
    use serde_json::json;

    async fn wait_until_idle(shared: &Shared) -> WorkerStatus {
        tokio::time::timeout(Duration::from_secs(2), async {
            loop {
                let status = shared.status();
                if !status.busy {
                    break status;
                }
                tokio::time::sleep(Duration::from_millis(5)).await;
            }
        })
        .await
        .unwrap()
    }

    #[test]
    fn rasterisers_have_licences_and_only_nvdiffrast_is_downloaded() {
        let dir = tempfile::tempdir().unwrap();
        let shared = Shared::new(&Config {
            profile: ProfileKind::Shape,
            data_dir: dir.path().to_path_buf(),
            speed: 0.01,
            vram_total_mb: DEFAULT_VRAM_MB,
        });
        for (id, licence, commercial_use) in [
            ("glaise", "Apache-2.0", CommercialUse::Allowed),
            ("nvdiffrast", "NVIDIA Source Code License (non-commercial)", CommercialUse::Forbidden),
        ] {
            let model = shared.profile.model(Some(id)).unwrap();
            assert_eq!(model.role.as_deref(), Some("rasteriser"));
            assert_eq!(model.licence.name, licence);
            assert_eq!(model.licence.commercial_use, commercial_use);
            assert!(
                shared
                    .manifest()
                    .tasks
                    .iter()
                    .all(|task| !task.models.iter().any(|model| model == id))
            );
        }
        // The worker's own is code: nothing to download or delete.
        assert!(shared.profile.model(Some("glaise")).unwrap().download_mb.is_none());
        assert!(shared.status().files.iter().all(|files| files.model != "glaise"));
        let fetch = |id: &str| FetchRequest { job_id: "download".into(), model: Some(id.into()) };
        assert!(shared.start_fetch(fetch("glaise")).is_err());
        assert!(shared.delete_files(DeleteFilesRequest { model: Some("glaise".into()) }).is_err());
        // nvdiffrast is a download that waits for the user's agreement (ADR 0057).
        assert_eq!(shared.profile.model(Some("nvdiffrast")).unwrap().download_mb, Some(17));
        let files = |status: WorkerStatus| {
            status.files.into_iter().find(|files| files.model == "nvdiffrast").unwrap().state
        };
        assert_eq!(files(shared.status()), FilesState::Missing);
    }

    #[tokio::test]
    async fn nvdiffrast_is_refused_until_it_is_downloaded() {
        let dir = tempfile::tempdir().unwrap();
        std::fs::create_dir_all(dir.path().join("inputs")).unwrap();
        std::fs::write(dir.path().join("inputs/picture.png"), b"png").unwrap();
        let shared = Shared::new(&Config {
            profile: ProfileKind::Shape,
            data_dir: dir.path().to_path_buf(),
            speed: 0.01,
            vram_total_mb: DEFAULT_VRAM_MB,
        });
        let generate = |job_id: &str| RunRequest {
            job_id: job_id.into(),
            task: "shape.generate".into(),
            model: None,
            params: json!({"image": "inputs/picture.png", "rasteriser": "nvdiffrast"}),
            output_dir: format!("jobs/{job_id}"),
        };

        shared.start_run(generate("refused")).unwrap();
        let job = wait_until_idle(&shared).await.job.unwrap();
        assert_eq!(job.state, WorkerJobState::Failed);
        assert_eq!(job.error.unwrap().code, ErrorCode::ModelMissing);

        shared
            .start_fetch(FetchRequest {
                job_id: "download".into(),
                model: Some("nvdiffrast".into()),
            })
            .unwrap();
        wait_until_idle(&shared).await;
        assert!(files::complete(dir.path(), "nvdiffrast"));
        shared.start_run(generate("drawn")).unwrap();
        let job = wait_until_idle(&shared).await.job.unwrap();
        assert_eq!(job.state, WorkerJobState::Succeeded);
        assert_eq!(job.result.unwrap().metadata["rasteriser"], "nvdiffrast");
    }

    #[tokio::test]
    async fn changing_models_releases_the_old_one_and_loads_only_the_requested_files() {
        let dir = tempfile::tempdir().unwrap();
        let shared = Shared::new(&Config {
            profile: ProfileKind::Image,
            data_dir: dir.path().to_path_buf(),
            speed: 0.01,
            vram_total_mb: DEFAULT_VRAM_MB,
        });
        shared.start_load(LoadRequest { job_id: "load".into(), model: None }).unwrap();
        let base = wait_until_idle(&shared).await.model.id.unwrap();
        let other = "flux-2-klein-4b-nf4";
        shared.delete_files(DeleteFilesRequest { model: Some(other.into()) }).unwrap();

        shared
            .start_run(RunRequest {
                job_id: "variant".into(),
                task: "image.generate".into(),
                model: Some(other.into()),
                params: json!({"prompt": "a blue teapot"}),
                output_dir: "jobs/variant".into(),
            })
            .unwrap();
        assert_eq!(shared.status().model.placement, Placement::None);
        let after = wait_until_idle(&shared).await;
        assert_eq!(after.model.id.as_deref(), Some(other));
        assert_eq!(after.job.unwrap().state, WorkerJobState::Succeeded);
        assert!(files::complete(dir.path(), other));
        shared.delete_files(DeleteFilesRequest { model: Some(base.clone()) }).unwrap();
        assert!(!files::complete(dir.path(), &base));
        assert_eq!(shared.status().model.id.as_deref(), Some(other));
    }

    #[tokio::test]
    async fn repaint_uses_the_selected_model_from_either_run_field() {
        use crate::glb::{Mesh, encode};
        use crate::tasks::repaint::{MODEL, MV_ADAPTER, TASK};

        let dir = tempfile::tempdir().unwrap();
        let shared = Shared::new(&Config {
            profile: ProfileKind::Shape,
            data_dir: dir.path().to_path_buf(),
            speed: 0.01,
            vram_total_mb: DEFAULT_VRAM_MB,
        });
        let mesh = Mesh {
            positions: vec![[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
            normals: vec![[0.0, 0.0, 1.0]; 3],
            indices: vec![0, 1, 2],
        };
        std::fs::write(dir.path().join("model.glb"), encode(&mesh, [0.5, 0.5, 0.5, 1.0])).unwrap();
        std::fs::write(dir.path().join("picture.png"), b"x").unwrap();

        for (job_id, model) in [("explicit", Some(MV_ADAPTER.into())), ("param", None)] {
            let mut params = json!({
                "source_model": "model.glb",
                "source_picture": "picture.png",
                "materials": true,
            });
            if model.is_none() {
                params["model"] = json!(MV_ADAPTER);
            }
            shared
                .start_run(RunRequest {
                    job_id: job_id.into(),
                    task: TASK.into(),
                    model,
                    params,
                    output_dir: format!("jobs/{job_id}"),
                })
                .unwrap();
            let finished = wait_until_idle(&shared).await.job.unwrap();
            assert_eq!(finished.model.as_deref(), Some(MV_ADAPTER));
            assert_eq!(finished.state, WorkerJobState::Succeeded, "{:?}", finished.error);
            assert_eq!(finished.result.unwrap().metadata["materials"], false);
        }
        assert!(!files::complete(dir.path(), MODEL));
    }

    #[tokio::test]
    async fn fetching_sets_the_animation_marker_without_loading() {
        let dir = tempfile::tempdir().unwrap();
        let shared = Shared::new(&Config {
            profile: ProfileKind::Animation,
            data_dir: dir.path().to_path_buf(),
            speed: 0.01,
            vram_total_mb: DEFAULT_VRAM_MB,
        });
        let initial = shared.status();
        assert_eq!(initial.files[0].state, FilesState::Missing);
        assert_eq!(initial.memory.unwrap().gpu.unwrap().vram_total_mb, DEFAULT_VRAM_MB);
        shared.start_fetch(FetchRequest { job_id: "download".into(), model: None }).unwrap();
        assert!(shared.status().busy);
        assert!(shared.park().await.is_err());
        assert!(shared.delete_files(DeleteFilesRequest { model: None }).is_err());

        let complete = wait_until_idle(&shared).await;
        assert_eq!(complete.model.placement, Placement::None);
        assert_eq!(complete.job.unwrap().kind, WorkerJobKind::Fetch);
        assert_eq!(complete.files[0].state, FilesState::Complete);
        shared.delete_files(DeleteFilesRequest { model: None }).unwrap();
        assert_eq!(shared.status().files[0].state, FilesState::Missing);
    }
}
