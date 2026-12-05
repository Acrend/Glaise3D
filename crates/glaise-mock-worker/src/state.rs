//! The state of the worker (where the model is, which job is running) and the job lifecycle.
//!
//! One job runs at a time. A job is a tokio task that walks through its stages, publishes its
//! progress in the shared state and checks for cancellation between steps. The lock is never held
//! across an `await`.

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};
use std::time::{Duration, Instant};

use glaise_protocol::common::{ErrorCode, ErrorInfo, Measure, Progress, TaskResult, TimestampMs};
use glaise_protocol::worker::{
    Accepted, Ack, ConfigRequest, DeleteFilesRequest, FetchRequest, FilesState, GpuReport,
    LoadRequest, MemoryReport, ModelDescriptor, ModelFiles, ModelStatus, Placement, RunRequest,
    WorkerJob, WorkerJobKind, WorkerJobState, WorkerManifest, WorkerStatus,
};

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
    placement: Placement,
    parking: bool,
    job: Option<WorkerJob>,
    /// Stored for the control plane's benefit; a mock has nothing to enforce.
    budgets: ConfigRequest,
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
                placement: Placement::None,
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
        let model = self.profile.model();
        let (vram, ram) = match (inner.placement, model) {
            (Placement::Gpu, Some(model)) => (model.memory.vram_mb, model.memory.ram_mb),
            (Placement::Ram, Some(model)) => (0, model.parked_ram_mb),
            _ => (0, BASE_RAM_MB),
        };
        WorkerStatus {
            name: self.profile.manifest.name.clone(),
            busy: is_busy(&inner),
            model: ModelStatus {
                id: model.filter(|_| inner.placement != Placement::None).map(|m| m.id.clone()),
                placement: inner.placement,
            },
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
            files: model
                .map(|model| {
                    if files::complete(&self.data_dir, &model.id) {
                        ModelFiles {
                            model: model.id.clone(),
                            state: FilesState::Complete,
                            disk_mb: model.download_mb.unwrap_or_default(),
                        }
                    } else {
                        let state = FilesState::Missing;
                        ModelFiles { model: model.id.clone(), state, disk_mb: 0 }
                    }
                })
                .into_iter()
                .collect(),
        }
    }

    pub fn start_run(self: &Arc<Self>, request: RunRequest) -> Result<Accepted, ApiError> {
        if !self.profile.manifest.tasks.iter().any(|t| t.name == request.task) {
            return Err(ApiError::invalid_params(format!("unknown task `{}`", request.task)));
        }
        let output_dir = safe_relative(&request.output_dir)
            .map_err(|e| ApiError::invalid_params(format!("`output_dir`: {e}")))?;
        let params = TaskParams::parse(&request.task, &request.params, &self.data_dir)
            .map_err(ApiError::invalid_params)?;
        let refusal = params.refusal(&self.data_dir);

        let mut stages = Vec::new();
        {
            let mut inner = self.lock();
            // A refused job loads nothing: it is accepted, then fails at once.
            if refusal.is_none() {
                // A worker without a model has nothing to load.
                if self.profile.model().is_some() {
                    stages.extend(loading_stage(inner.placement));
                }
                stages.extend(params.stages());
            }
            self.begin(&mut inner, &request.job_id, WorkerJobKind::Run, &stages)?;
        }
        if let Some(error) = refusal {
            self.finish(Err(Stop::Failed(error)));
            return Ok(Accepted { job_id: request.job_id });
        }
        let job = self.clone();
        tokio::spawn(async move {
            let started = Instant::now();
            let outcome = match job.walk(&stages, params.simulate_failure()).await {
                Ok(()) => job.write_outputs(params, output_dir, started).await,
                Err(stop) => Err(stop),
            };
            job.finish(outcome);
        });
        Ok(Accepted { job_id: request.job_id })
    }

    pub fn start_load(self: &Arc<Self>, request: LoadRequest) -> Result<Accepted, ApiError> {
        self.known_model(request.model.as_deref())?;
        let mut stages = Vec::new();
        {
            let mut inner = self.lock();
            stages.extend(loading_stage(inner.placement));
            self.begin(&mut inner, &request.job_id, WorkerJobKind::Load, &stages)?;
        }
        let job = self.clone();
        tokio::spawn(async move {
            let outcome = job.walk(&stages, None).await.map(|()| TaskResult::default());
            job.finish(outcome);
        });
        Ok(Accepted { job_id: request.job_id })
    }

    pub fn start_fetch(self: &Arc<Self>, request: FetchRequest) -> Result<Accepted, ApiError> {
        let model = self.known_model(request.model.as_deref())?.id.clone();
        let stages = [Stage {
            name: "downloading",
            label: "Downloading the model",
            steps: 10,
            millis: 2400,
        }];
        self.begin(&mut self.lock(), &request.job_id, WorkerJobKind::Fetch, &stages)?;
        let job = self.clone();
        tokio::spawn(async move {
            let outcome = job.walk(&stages, None).await.and_then(|()| {
                files::set_complete(&job.data_dir, &model, true)
                    .map(|()| TaskResult::default())
                    .map_err(|error| internal(format!("cannot record model files: {error}")))
            });
            job.finish(outcome);
        });
        Ok(Accepted { job_id: request.job_id })
    }

    pub fn delete_files(&self, request: DeleteFilesRequest) -> Result<Ack, ApiError> {
        let model = self.known_model(request.model.as_deref())?;
        let inner = self.lock();
        refuse_if_busy(&inner)?;
        if inner.placement != Placement::None {
            return Err(ApiError::conflict("unload the model before deleting its files"));
        }
        files::set_complete(&self.data_dir, &model.id, false)
            .map_err(|error| ApiError::internal(format!("cannot delete model files: {error}")))?;
        Ok(Ack {})
    }

    /// The model of this worker, when `id` names it or names none.
    fn known_model(&self, id: Option<&str>) -> Result<&ModelDescriptor, ApiError> {
        let Some(model) = self.profile.model() else {
            return Err(ApiError::invalid_params("this worker has no model"));
        };
        if id.is_some_and(|id| id != model.id) {
            return Err(ApiError::invalid_params(format!(
                "unknown model, this worker offers `{}`",
                model.id
            )));
        }
        Ok(model)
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
            if inner.placement != Placement::Gpu {
                return Ok(Ack {});
            }
            inner.parking = true;
        }
        let parking = Parking(self);
        tokio::time::sleep(Duration::from_secs_f64(PARK_SECONDS * f64::from(self.speed))).await;
        self.lock().placement = Placement::Ram;
        drop(parking);
        Ok(Ack {})
    }

    pub fn unload(&self) -> Result<Ack, ApiError> {
        let mut inner = self.lock();
        refuse_if_busy(&inner)?;
        inner.placement = Placement::None;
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
        stages: &[Stage],
    ) -> Result<(), ApiError> {
        refuse_if_busy(inner)?;
        self.cancel.store(false, Ordering::SeqCst);
        let first = stages.first();
        inner.job = Some(WorkerJob {
            id: id.to_owned(),
            kind,
            model: self
                .profile
                .model()
                .filter(|_| kind == WorkerJobKind::Fetch)
                .map(|model| model.id.clone()),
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
    /// so it can only grow.
    async fn walk(&self, stages: &[Stage], failure: Option<SimulatedFailure>) -> Result<(), Stop> {
        let total: u64 = stages.iter().map(|s| s.millis).sum();
        let mut elapsed = 0.0_f64;
        for stage in stages {
            let ticks = stage.steps.max(1);
            let tick_ms = stage.millis as f64 / f64::from(ticks);
            for tick in 1..=ticks {
                if self.cancel.load(Ordering::SeqCst) {
                    return Err(Stop::Cancelled);
                }
                tokio::time::sleep(Duration::from_secs_f64(
                    tick_ms * f64::from(self.speed) / 1000.0,
                ))
                .await;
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
                let model = self.profile.model().map(|model| model.id.as_str());
                if let Some(model) = model.filter(|id| *id != crate::tasks::animation::MODEL) {
                    files::set_complete(&self.data_dir, model, true)
                        .map_err(|error| internal(format!("cannot record model files: {error}")))?;
                }
                self.lock().placement = Placement::Gpu;
            }
        }
        if self.cancel.load(Ordering::SeqCst) {
            return Err(Stop::Cancelled);
        }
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
        let need = self.profile.model().map(|model| model.memory).unwrap_or_default();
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
            inner.placement = Placement::None;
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

        let complete = tokio::time::timeout(Duration::from_secs(2), async {
            loop {
                let status = shared.status();
                if !status.busy {
                    break status;
                }
                tokio::time::sleep(Duration::from_millis(5)).await;
            }
        })
        .await
        .unwrap();
        assert_eq!(complete.model.placement, Placement::None);
        assert_eq!(complete.job.unwrap().kind, WorkerJobKind::Fetch);
        assert_eq!(complete.files[0].state, FilesState::Complete);
        shared.delete_files(DeleteFilesRequest { model: None }).unwrap();
        assert_eq!(shared.status().files[0].state, FilesState::Missing);
    }
}
