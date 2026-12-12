//! Public API v1: what the interface and other clients exchange with the control plane.
//!
//! All paths start with `/api/v1`. Errors are answered with an HTTP error status and an
//! [`ApiError`] body. Live updates come as server-sent events carrying an [`Event`].
//!
//! | Operation | Request | Answer |
//! | --- | --- | --- |
//! | `GET /system` | | [`SystemInfo`] |
//! | `PUT /system/budget` | [`ChooseBudget`] | [`SystemInfo`] |
//! | `POST /workers/{name}/park` | | [`WorkerInfo`] |
//! | `POST /workers/{name}/unload` | | [`WorkerInfo`] |
//! | `POST /models/{id}/download` | | 202 [`WorkerInfo`] |
//! | `DELETE /models/{id}/files` | | [`WorkerInfo`] |
//! | `GET /settings/hugging-face` | | [`HuggingFaceState`] |
//! | `PUT /settings/hugging-face` | [`SetHuggingFaceToken`] | [`HuggingFaceState`] |
//! | `DELETE /settings/hugging-face` | | [`HuggingFaceState`] |
//! | `GET /access` | | [`AccessState`] |
//! | `POST /access` | [`AccessRequest`] | 204, and a session cookie when the gate is on |
//! | `DELETE /access` | | 204 |

use serde::{Deserialize, Serialize};
use serde_json::Value;
use utoipa::ToSchema;

use crate::common::{ErrorInfo, MemoryNeed, Progress, Secret, TaskResult, TimestampMs};
use crate::worker::{TaskDescriptor, WorkerManifest, WorkerStatus};

/// Life of a job in the control plane's queue.
///
/// `queued → running → succeeded | failed | cancelled`. A queued job can be cancelled directly.
/// A job that was running when the control plane stopped is `interrupted` at the next start.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum JobState {
    Queued,
    Running,
    Succeeded,
    Failed,
    Cancelled,
    Interrupted,
}

impl JobState {
    /// True once the job can no longer change.
    pub fn is_final(self) -> bool {
        !matches!(self, Self::Queued | Self::Running)
    }
}

/// The task of a picture brought by the user. `POST /api/v1/imports/image` records it as a job
/// that has already succeeded, so that a file is found the same way whether a model made it or
/// a person brought it.
pub const IMPORT_IMAGE_TASK: &str = "image.import";

/// The `worker` of a job the control plane carried out itself.
pub const CONTROL_PLANE: &str = "glaise";

/// The role of the artefact that is the 3D model of a result, by convention between workers.
pub const MODEL_ROLE: &str = "model";

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct Job {
    pub id: String,
    /// Task name, for example `image.generate`.
    pub task: String,
    #[schema(value_type = Object)]
    pub params: Value,
    pub state: JobState,
    /// Name of the worker that offers the task, or `glaise` for what the control plane does
    /// itself (importing a picture).
    pub worker: String,
    /// Present while the job is running.
    pub progress: Option<Progress>,
    /// Present once the job has succeeded.
    pub result: Option<TaskResult>,
    /// Present once the job has failed or was interrupted.
    pub error: Option<ErrorInfo>,
    pub created_at: TimestampMs,
    pub started_at: Option<TimestampMs>,
    pub ended_at: Option<TimestampMs>,
    /// The job whose file this one was given: the picture of a 3D model, the latent of an
    /// export. Absent for a job that starts from its parameters alone.
    pub parent: Option<String>,
    /// The creation the job belongs to: the identifier of the first job of its line (its own
    /// when it has no parent).
    pub creation: String,
    /// For a job that starts a creation from a file of another one (an edited picture, a piece
    /// of a character): the job that wrote that file. Unlike a parent, the source may be
    /// deleted without this job.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source: Option<String>,
    /// What the control plane will create when this job succeeds (see [`Step`]). Nothing of it
    /// is created when the job fails or is cancelled.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub then: Vec<Step>,
}

/// A job to create when another one succeeds, on a file that job made.
///
/// Steps make a chain that needs no client to stay open: a picture, then its 3D model, then a
/// rig, then clips. Each step names the task, its own parameters, and which file of the job
/// before it goes into which parameter.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct Step {
    /// Task name of the job to create, for example `shape.generate`.
    pub task: String,
    /// Its parameters, without the files it is given.
    #[schema(value_type = Object)]
    pub params: Value,
    /// Name of the parameter that receives the file, for example `image`.
    pub param: String,
    /// Role of the artefact of the finished job to give, for example `image` or `model`.
    pub role: String,
    /// Other files of the finished job, each into a parameter of its own, for a task that takes
    /// more than one: a repaint is given the model of a generation and its cut-out picture.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub files: Vec<StepFile>,
    /// What to create in turn when the job of this step succeeds.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    #[schema(no_recursion)]
    pub then: Vec<Step>,
}

/// One more file of the job before that a step is given (see [`Step::files`]).
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct StepFile {
    /// Name of the parameter that receives the file, for example `source_picture`.
    pub param: String,
    /// Role of the artefact of the finished job to give, for example `cut_out`.
    pub role: String,
}

/// A picture and everything that was made from it.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct Creation {
    /// The identifier of its first job.
    pub id: String,
    /// Every job of the creation, oldest first: the first one is where it started.
    pub jobs: Vec<Job>,
    /// When its latest job was created.
    pub updated_at: TimestampMs,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct CreationList {
    /// Most recently updated first, unless another order was asked for.
    pub creations: Vec<Creation>,
    /// How many creations the filters let through in all: the list holds `limit` of them at
    /// most, from `offset` on.
    #[serde(default)]
    pub total: u32,
}

/// How the picture of a creation came to be, to narrow the library.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum PictureOrigin {
    /// A model made it from a prompt.
    Generated,
    /// The user brought the file.
    Brought,
}

/// Whether a creation has a finished 3D model, to narrow the library.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum ModelFilter {
    With,
    Without,
}

/// The order of the library.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum CreationOrder {
    /// The creation that got a job most recently first.
    #[default]
    Updated,
    /// The creation that started most recently first.
    Newest,
    /// The creation that started first first.
    Oldest,
    /// The creation whose picture got the best mark at its latest review first; those that
    /// were never reviewed come last, the latest activity first.
    Mark,
}

/// Answer to a deletion.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct Deleted {
    /// The jobs that no longer exist: the one asked for and every job made from it.
    pub jobs: Vec<String>,
}

/// The library of the prototype the control plane was given to read, and how much of it is
/// already here.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct PrototypeLibrary {
    /// False when no library was given, or when the folder holds no item.
    pub available: bool,
    /// How many items the library holds.
    pub items: u32,
    /// How many of them were imported.
    pub imported: u32,
}

/// Body of `POST /api/v1/imports/prototype`.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct ImportPrototype {
    /// How many items to import in this request: 10 by default, 50 at most.
    pub limit: Option<u32>,
}

/// What one request imported from the library of the prototype.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct PrototypeImported {
    /// The creations that were made, one per item.
    pub imported: Vec<String>,
    /// The items that could not be imported, with the reason.
    pub skipped: Vec<SkippedItem>,
    /// How many items are still to import.
    pub remaining: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct SkippedItem {
    /// The folder of the item in the library.
    pub item: String,
    pub reason: String,
}

/// Body of `POST /api/v1/jobs`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct CreateJob {
    pub task: String,
    #[schema(value_type = Object)]
    pub params: Value,
    /// A job whose creation this one joins when its parameters name no file of a job: the
    /// picture of a garment drawn for a rigged character belongs with that character.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attach_to: Option<String>,
    /// Jobs to create when this one succeeds, each given a file of it.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub then: Vec<Step>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct JobList {
    /// Most recent first.
    pub jobs: Vec<Job>,
}

/// A task a client may ask for, with the worker that offers it.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct TaskInfo {
    pub worker: String,
    pub task: TaskDescriptor,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct TaskList {
    pub tasks: Vec<TaskInfo>,
}

/// Whether results are real.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum Mode {
    /// A worker has not answered yet and none is known to fake its results: it is too early to
    /// say. A worker that never starts keeps the application here.
    Starting,
    /// At least one worker fakes its results.
    Demo,
    /// Every worker has answered and none fakes its results.
    Live,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct SystemInfo {
    /// Version of the control plane, for example `0.1.0`.
    pub version: String,
    pub mode: Mode,
    pub workers: Vec<WorkerInfo>,
    /// Memory the application may use: what the gauges are measured against.
    pub budget: Option<MemoryNeed>,
    /// Hardware observed by the control plane.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub hardware: Option<Hardware>,
    /// Where the active budget came from, if there is one.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub budget_origin: Option<BudgetOrigin>,
    /// The engines of the workers, when this control plane starts its workers from engines of
    /// this machine (`--launch local`). Absent otherwise: Docker or the demo brings the workers.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub engines: Option<Engines>,
}

/// The engines of the workers: what each worker runs on when it is started without Docker
/// (Python, PyTorch, the CUDA libraries, compiled parts). ADR 0063.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct Engines {
    /// The version of the NVIDIA driver, when one was found.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub driver: Option<String>,
    /// False when no NVIDIA driver was found or it is too old for the engines that use the GPU
    /// (the oldest one they run on is `driver_minimum`): those are not offered.
    pub driver_supported: bool,
    /// The oldest major version of the driver the engines run on, for example 570.
    pub driver_minimum: u32,
    /// One per worker, in the order of the application's stages.
    pub engines: Vec<EngineInfo>,
}

/// The engine of one worker.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct EngineInfo {
    /// The worker that runs on it.
    pub worker: String,
    pub state: EngineState,
    /// Whether it runs on the GPU, and so needs a supported NVIDIA driver.
    pub gpu: bool,
    /// Space it takes on disk, in mebibytes, once installed. A package that several engines
    /// share is counted in each.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub disk_mb: Option<u64>,
    /// Where an installation under way stands.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub progress: Option<EngineProgress>,
    /// Why the last installation failed.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum EngineState {
    /// Not on this machine: the worker does not run.
    Absent,
    /// Being installed or brought up to date; `progress` says where.
    Installing,
    /// Complete: the worker runs on it.
    Installed,
    /// Complete, but installed from other lock files than those of this version of Glaise3D:
    /// the worker runs, and installing again brings the engine up to date.
    Outdated,
    /// The last installation stopped before its end; `error` says why.
    Failed,
}

/// One step of an installation: `step` of `steps`, what it does.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct EngineProgress {
    pub step: u32,
    pub steps: u32,
    /// What the step installs, as the installer names it (a package set, a file).
    pub label: String,
}

/// The hardware seen at detection time. Individual figures may be unavailable.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct Hardware {
    /// Name of the card reported by a worker.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub gpu: Option<String>,
    /// Total memory on the card, in mebibytes.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub vram_total_mb: Option<u32>,
    /// Total system RAM, in mebibytes.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ram_total_mb: Option<u32>,
}

/// Source of the active memory budget.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum BudgetOrigin {
    /// The user's saved choice.
    Chosen,
    /// The limits configured on the server.
    Configured,
    /// The estimate from available memory.
    Detected,
}

/// Body of `PUT /api/v1/system/budget`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct ChooseBudget {
    /// The user's limits, or null to forget them and detect the budget again.
    #[serde(default)]
    pub budget: Option<MemoryNeed>,
}

/// Where the Hugging Face token the workers use comes from.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum HuggingFaceSource {
    /// The user entered it in the interface.
    Interface,
    /// The control plane found `HF_TOKEN` in its environment.
    Environment,
}

/// Whether a Hugging Face token is set. The token itself is never given back.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct HuggingFaceState {
    pub configured: bool,
    /// Null when no token is set.
    pub source: Option<HuggingFaceSource>,
}

/// Body of `PUT /api/v1/settings/hugging-face`.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct SetHuggingFaceToken {
    /// A token of the Hub, such as `hf_...`: not empty, no whitespace.
    #[schema(value_type = String)]
    pub token: Secret,
}

/// A configured worker as the control plane last saw it.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct WorkerInfo {
    pub name: String,
    pub reachable: bool,
    /// Absent until the worker has been reached once.
    pub manifest: Option<WorkerManifest>,
    /// Absent while the worker is unreachable.
    pub status: Option<WorkerStatus>,
}

/// What the event stream carries. The `type` field tells the variants apart.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum Event {
    /// A job was created or changed (state, progress, result).
    Job { job: Box<Job> },
    /// The control plane observed a change in workers or their status.
    Workers { workers: Vec<WorkerInfo> },
    /// Jobs were deleted, with their files.
    Deleted { jobs: Vec<String> },
    /// An engine was installed, deleted, or moved on in its installation.
    Engines { engines: Engines },
}

/// Whether this client may use the API. Answer of `GET /api/v1/access`, which needs no session.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct AccessState {
    /// True when the control plane asks for the access token: it was started with one.
    pub required: bool,
    /// True when this client may use the rest of the API: no token is required, or the request
    /// carried a live session.
    pub granted: bool,
}

/// Body of `POST /api/v1/access`: the token chosen by the owner, given once for a session.
#[derive(Clone, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct AccessRequest {
    pub token: String,
}

// Written by hand so that a request logged by mistake never shows the token.
impl std::fmt::Debug for AccessRequest {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.debug_struct("AccessRequest").finish_non_exhaustive()
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct ApiError {
    pub error: ErrorInfo,
}
