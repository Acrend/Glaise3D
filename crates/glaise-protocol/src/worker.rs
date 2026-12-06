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
//! | `POST /v1/fetch` | [`FetchRequest`] | [`Accepted`]: download files without loading, or 409 when busy |
//! | `POST /v1/files/delete` | [`DeleteFilesRequest`] | [`Ack`], or 409 when busy or loaded |
//! | `POST /v1/cancel` | | [`Ack`]: the running job ends as `cancelled` at its next checkpoint |
//! | `POST /v1/park` | | [`Ack`]: model moved from VRAM to RAM, or 409 when busy |
//! | `POST /v1/unload` | | [`Ack`]: model dropped from memory, or 409 when busy |
//! | `POST /v1/config` | [`ConfigRequest`] | [`Ack`] |
//!
//! Errors are answered with an HTTP error status and an [`ErrorInfo`] body.

use serde::{Deserialize, Serialize};
use serde_json::Value;
use utoipa::ToSchema;

use crate::common::{ErrorInfo, Lane, MemoryNeed, Progress, Secret, TaskResult, TimestampMs};

/// Version of the protocol these types describe.
pub const PROTOCOL: ProtocolVersion = ProtocolVersion { major: 1, minor: 4 };

/// Paths of the operations, relative to the worker's base URL.
pub mod paths {
    pub const MANIFEST: &str = "/v1/manifest";
    pub const STATUS: &str = "/v1/status";
    pub const RUN: &str = "/v1/run";
    pub const LOAD: &str = "/v1/load";
    /// Download the files of a model.
    pub const FETCH: &str = "/v1/fetch";
    /// Delete the files of a model.
    pub const DELETE_FILES: &str = "/v1/files/delete";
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
    /// Identifier of the default model the task needs in memory, if any.
    pub model: Option<String>,
    /// Models the task can run with; empty means only the default model.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub models: Vec<String>,
    /// JSON Schema of the task's parameters.
    #[schema(value_type = Object)]
    pub params_schema: Value,
    /// True when what the task makes is the start of a creation of its own even though it is
    /// given a file of another job: a picture redrawn from a picture, a piece of a character.
    /// Such a job has no parent; it remembers where it comes from as its `source`.
    #[serde(default)]
    pub starts_creation: bool,
}

/// A model a worker can load, with what it costs and what its licence allows.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct ModelDescriptor {
    pub id: String,
    pub title: String,
    /// A stable role grouping interchangeable models, such as `image` or `judge`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub role: Option<String>,
    /// Identifier of the base model for this variant.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub variant_of: Option<String>,
    /// Short name of the variant, for example `nf4`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub variant: Option<String>,
    /// One sentence describing what the model is good at.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub summary: Option<String>,
    pub licence: Licence,
    /// Measured peak while the model is on the GPU and working.
    pub memory: MemoryNeed,
    /// RAM the model occupies once parked.
    pub parked_ram_mb: u32,
    /// Least memory needed when parts of the model take turns on the GPU.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reduced_memory: Option<MemoryNeed>,
    /// Figures that replace `memory` and `reduced_memory` for the jobs whose parameters ask for
    /// more, such as a larger grid. Empty when one pair of figures holds for every job.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub needs: Vec<ParamNeed>,
    /// Size of the files to download, in mebibytes.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub download_mb: Option<u32>,
    /// Page of the model where the user accepts its terms, when the Hub gates its files behind
    /// an account (and a token, in the interface). Absent for a model anyone may download.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub access_url: Option<String>,
}

/// What a job of a model needs when one of its parameters reaches a threshold.
///
/// It applies to a job whose parameter `param` is a number of at least `at_least`. When several
/// apply, the control plane plans with the largest of their figures.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct ParamNeed {
    /// Name of a parameter of the task, for example `resolution`.
    pub param: String,
    /// Least value of the parameter from which these figures hold.
    pub at_least: f64,
    /// Measured peak of such a job with the model on the GPU and working.
    pub memory: MemoryNeed,
    /// Least memory such a job needs when parts of the model take turns on the GPU. Absent
    /// when such a job has no reduced mode: then it runs only with `memory`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reduced_memory: Option<MemoryNeed>,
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
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct MemoryReport {
    pub vram_used_mb: u32,
    pub ram_used_mb: u32,
    /// Whole-card figures from the driver, when available.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub gpu: Option<GpuReport>,
}

/// The GPU as seen by the worker's driver.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct GpuReport {
    /// Name of the card.
    pub name: String,
    /// Total memory on the card, in mebibytes.
    pub vram_total_mb: u32,
    /// Free memory on the card across all processes, in mebibytes.
    pub vram_free_mb: u32,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct WorkerStatus {
    pub name: String,
    /// True while a job is running. A busy worker refuses new jobs, memory moves and file deletion.
    pub busy: bool,
    pub model: ModelStatus,
    /// The running job, or the last one until another replaces it.
    pub job: Option<WorkerJob>,
    pub memory: Option<MemoryReport>,
    /// On-disk state of the models whose files this worker manages.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub files: Vec<ModelFiles>,
    /// Space all the files this worker manages occupy, in mebibytes, each file counted once even
    /// when several models read it. Absent when the worker does not report it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub files_disk_mb: Option<u32>,
}

/// The files of one model in the worker's cache.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct ModelFiles {
    /// Identifier of the model in the manifest.
    pub model: String,
    /// Whether the files are available locally.
    pub state: FilesState,
    /// Space the files this model wants occupy, in mebibytes, including files it shares with
    /// another model. Other files of the same repositories are not counted.
    pub disk_mb: u32,
}

/// Availability of the model files on disk.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum FilesState {
    /// No files are present.
    Missing,
    /// Some files exist but the model cannot be used offline.
    Partial,
    /// The model can be used offline.
    Complete,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct WorkerJob {
    /// The identifier the control plane sent with the request.
    pub id: String,
    pub kind: WorkerJobKind,
    /// The model chosen for this job, if reported by the worker.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub model: Option<String>,
    pub state: WorkerJobState,
    pub progress: Progress,
    /// Present after a successful run. Load and fetch jobs have no task artefacts.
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
    /// Downloading model files without loading them.
    Fetch,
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
    /// Model to run with; absent for the task's default model.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub model: Option<String>,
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

/// Start a download without loading the model.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct FetchRequest {
    /// Chosen by the control plane; the worker reports the download under this identifier.
    pub job_id: String,
    /// Model to download; absent for the worker's default model.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub model: Option<String>,
}

/// Delete local files for a model.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct DeleteFilesRequest {
    /// Model whose files to delete; absent for the worker's default model.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub model: Option<String>,
}

/// Limits the worker must stay within. Absent fields keep their current value.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct ConfigRequest {
    pub vram_budget_mb: Option<u32>,
    pub ram_budget_mb: Option<u32>,
    /// The Hugging Face token the user entered in the interface. Unlike the limits, an absent
    /// token is meaningful: the worker forgets the one it was given and goes back to its
    /// environment. Never logged, never echoed.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    #[schema(value_type = Option<String>)]
    pub hugging_face_token: Option<Secret>,
}

/// The job was started; follow it through `status`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct Accepted {
    pub job_id: String,
}

/// The operation was carried out.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct Ack {}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn protocol_1_1_workers_need_no_new_fields() {
        let status: WorkerStatus = serde_json::from_value(json!({
            "name": "image",
            "busy": false,
            "model": { "placement": "none" },
            "job": null,
            "memory": { "ram_used_mb": 10, "vram_used_mb": 0 }
        }))
        .unwrap();
        assert!(status.files.is_empty());
        assert!(status.memory.unwrap().gpu.is_none());

        let model: ModelDescriptor = serde_json::from_value(json!({
            "id": "image",
            "title": "Image",
            "licence": { "name": "MIT", "commercial_use": "allowed" },
            "memory": { "ram_mb": 100, "vram_mb": 200 },
            "parked_ram_mb": 100
        }))
        .unwrap();
        assert!(model.reduced_memory.is_none());
        assert!(model.needs.is_empty());
        assert!(model.download_mb.is_none());
    }

    #[test]
    fn protocol_1_2_manifests_and_runs_can_omit_model_choice() {
        let task = json!({
            "name": "image.generate", "title": "Generate an image", "lane": "gpu",
            "model": "base", "params_schema": {}, "starts_creation": false
        });
        let descriptor: TaskDescriptor = serde_json::from_value(task.clone()).unwrap();
        assert!(descriptor.models.is_empty());
        assert_eq!(serde_json::to_value(descriptor).unwrap(), task);

        let run = json!({
            "job_id": "job", "task": "image.generate", "params": {}, "output_dir": "jobs/job"
        });
        let request: RunRequest = serde_json::from_value(run.clone()).unwrap();
        assert!(request.model.is_none());
        assert_eq!(serde_json::to_value(request).unwrap(), run);
    }
}
