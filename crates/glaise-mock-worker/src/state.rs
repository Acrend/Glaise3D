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
    Accepted, Ack, ConfigRequest, LoadRequest, MemoryReport, ModelStatus, Placement, RunRequest,
    WorkerJob, WorkerJobKind, WorkerJobState, WorkerManifest, WorkerStatus,
};

use crate::Config;
use crate::error::ApiError;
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
    job: Option<WorkerJob>,
    /// Stored for the control plane's benefit; a mock has nothing to enforce.
    budgets: ConfigRequest,
}

pub struct Shared {
    profile: Profile,
    data_dir: PathBuf,
    speed: f32,
    cancel: AtomicBool,
    inner: Mutex<Inner>,
}

impl Shared {
    pub fn new(config: &Config) -> Arc<Self> {
        Arc::new(Self {
            profile: Profile::new(config.profile),
            data_dir: config.data_dir.clone(),
            speed: config.speed,
            cancel: AtomicBool::new(false),
            inner: Mutex::new(Inner {
                placement: Placement::None,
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
        let (vram, ram) = match inner.placement {
            Placement::Gpu => (model.memory.vram_mb, model.memory.ram_mb),
            Placement::Ram => (0, model.parked_ram_mb),
            Placement::None => (0, BASE_RAM_MB),
        };
        WorkerStatus {
            name: self.profile.manifest.name.clone(),
            busy: is_busy(&inner),
            model: ModelStatus {
                id: (inner.placement != Placement::None).then(|| model.id.clone()),
                placement: inner.placement,
            },
            job: inner.job.clone(),
            memory: Some(MemoryReport { vram_used_mb: vram, ram_used_mb: ram }),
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
                stages.extend(loading_stage(inner.placement));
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
        let model = self.profile.model();
        if request.model.as_ref().is_some_and(|m| *m != model.id) {
            return Err(ApiError::invalid_params(format!(
                "unknown model, this worker offers `{}`",
                model.id
            )));
        }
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

    /// Ask the running job to stop at its next step. Cancelling when nothing runs is harmless,
    /// because a job may well finish between the control plane's decision and its request.
    pub fn cancel(&self) -> Ack {
        if is_busy(&self.lock()) {
            self.cancel.store(true, Ordering::SeqCst);
        }
        Ack {}
    }

    /// How long moving the model out of the GPU is made to take: a real worker needs seconds
    /// for it, and the control plane must not stand still meanwhile.
    pub fn park_delay(&self) -> Duration {
        if self.lock().placement == Placement::Gpu {
            Duration::from_secs_f64(PARK_SECONDS * f64::from(self.speed))
        } else {
            Duration::ZERO
        }
    }

    pub fn park(&self) -> Result<Ack, ApiError> {
        let mut inner = self.lock();
        refuse_if_busy(&inner)?;
        if inner.placement == Placement::Gpu {
            inner.placement = Placement::Ram;
        }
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
                self.lock().placement = Placement::Gpu;
            }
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
        let need = self.profile.model().memory;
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

fn is_busy(inner: &Inner) -> bool {
    inner.job.as_ref().is_some_and(|j| j.state == WorkerJobState::Running)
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
