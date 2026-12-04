//! Worker protocol v1: HTTP and JSON between the control plane and one model worker.
//!
//! A worker serves one model family, runs one job at a time and keeps its model between jobs.
//! The control plane decides when a worker runs, parks its model in RAM or unloads it; a worker
//! never decides that on its own.
//!
//! | Operation | Request | Answer |
//! | --- | --- | --- |
//! | `GET  /v1/manifest` | | [`WorkerManifest`]: what the worker offers; constant while it runs |
//! | `GET  /v1/status` | | [`WorkerStatus`]: model placement, current or last job |
//! | `POST /v1/run` | [`RunRequest`] | [`Accepted`], or 409 when busy |
//! | `POST /v1/load` | [`LoadRequest`] | [`Accepted`]: loading is a job too, it can take minutes |
//! | `POST /v1/cancel` | | [`Ack`]: the running job ends as `cancelled` at its next checkpoint |
//! | `POST /v1/park` | | [`Ack`]: model moved from VRAM to RAM, or 409 when busy |
//! | `POST /v1/unload` | | [`Ack`]: model dropped from memory, or 409 when busy |
//! | `POST /v1/config` | [`ConfigRequest`] | [`Ack`] |
//!
//! Errors are answered with an HTTP error status and an [`ErrorInfo`] body.

use serde::{Deserialize, Serialize};
use serde_json::Value;
use utoipa::ToSchema;

use crate::common::{ErrorInfo, Lane, MemoryNeed, Progress, TaskResult, TimestampMs};

/// Version of the protocol these types describe.
pub const PROTOCOL: ProtocolVersion = ProtocolVersion { major: 1, minor: 0 };

/// Paths of the operations, relative to the worker's base URL.
pub mod paths {
    pub const MANIFEST: &str = "/v1/manifest";
    pub const STATUS: &str = "/v1/status";
    pub const RUN: &str = "/v1/run";
    pub const LOAD: &str = "/v1/load";
    pub const CANCEL: &str = "/v1/cancel";
    pub const PARK: &str = "/v1/park";
    pub const UNLOAD: &str = "/v1/unload";
    pub const CONFIG: &str = "/v1/config";
}

/// A change of `major` breaks compatibility; a change of `minor` only adds.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct ProtocolVersion {
    pub major: u32,
    pub minor: u32,
}

/// What a worker offers. The control plane reads it once, when the worker is first reached.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct WorkerManifest {
    pub protocol: ProtocolVersion,
    /// Unique name of the worker, for example `image`.
    pub name: String,
    /// True for a worker that fakes its results (demo mode, tests).
    pub simulated: bool,
    pub tasks: Vec<TaskDescriptor>,
    pub models: Vec<ModelDescriptor>,
}

/// One kind of work a worker can do.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct TaskDescriptor {
    /// Unique across workers, written `<family>.<verb>`, for example `image.generate`.
    pub name: String,
    pub title: String,
    pub lane: Lane,
    /// Identifier of the model the task needs in memory, if any.
    pub model: Option<String>,
    /// JSON Schema of the task's parameters.
    #[schema(value_type = Object)]
    pub params_schema: Value,
}

/// A model a worker can load, with what it costs and what its licence allows.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct ModelDescriptor {
    pub id: String,
    pub title: String,
    pub licence: Licence,
    /// Measured peak while the model is on the GPU and working.
    pub memory: MemoryNeed,
    /// RAM the model occupies once parked.
    pub parked_ram_mb: u32,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct Licence {
    /// Name as its authors write it, for example `Apache-2.0` or `FLUX Non-Commercial License`.
    pub name: String,
    pub url: Option<String>,
    pub commercial_use: CommercialUse,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum CommercialUse {
    Allowed,
    /// Allowed under conditions the licence text spells out.
    Conditional,
    Forbidden,
}

/// Where a worker's model currently is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum Placement {
    /// In VRAM, ready to work.
    Gpu,
    /// Parked in system RAM: back on the GPU in seconds.
    Ram,
    /// Not in memory: the next task pays the full loading time.
    None,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct ModelStatus {
    /// Identifier of the model in memory; absent when `placement` is `none`.
    pub id: Option<String>,
    pub placement: Placement,
}

/// Memory of the worker process as the system reports it, in mebibytes.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct MemoryReport {
    pub vram_used_mb: u32,
    pub ram_used_mb: u32,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct WorkerStatus {
    pub name: String,
    /// True while a job is running. A busy worker refuses `run`, `load`, `park` and `unload`.
    pub busy: bool,
    pub model: ModelStatus,
    /// The running job, or the last one until another replaces it.
    pub job: Option<WorkerJob>,
    pub memory: Option<MemoryReport>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct WorkerJob {
    /// The identifier the control plane sent with the request.
    pub id: String,
    pub kind: WorkerJobKind,
    pub state: WorkerJobState,
    pub progress: Progress,
    /// Present once `state` is `succeeded` (empty for a `load` job).
    pub result: Option<TaskResult>,
    /// Present once `state` is `failed`.
    pub error: Option<ErrorInfo>,
    pub started_at: TimestampMs,
    pub ended_at: Option<TimestampMs>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum WorkerJobKind {
    Run,
    Load,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum WorkerJobState {
    Running,
    Succeeded,
    Failed,
    Cancelled,
}

impl WorkerJobState {
    pub fn is_finished(self) -> bool {
        self != Self::Running
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct RunRequest {
    /// Chosen by the control plane; the worker reports the job under this identifier.
    pub job_id: String,
    /// A task name from the worker's manifest.
    pub task: String,
    /// Parameters matching the task's `params_schema`.
    #[schema(value_type = Object)]
    pub params: Value,
    /// Directory for the task's files, relative to the shared data directory. The worker creates it.
    pub output_dir: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct LoadRequest {
    pub job_id: String,
    /// A model identifier from the manifest; absent to load the worker's default model.
    pub model: Option<String>,
}

/// Limits the worker must stay within. Absent fields keep their current value.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct ConfigRequest {
    pub vram_budget_mb: Option<u32>,
    pub ram_budget_mb: Option<u32>,
}

/// The job was started; follow it through `status`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct Accepted {
    pub job_id: String,
}

/// The operation was carried out.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct Ack {}
