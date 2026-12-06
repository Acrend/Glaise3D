//! Shapes shared by the worker protocol and the public API.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use utoipa::ToSchema;

/// A secret text, such as an access token of a model hub. It serialises as a plain string, and
/// its `Debug` form hides it, so that a log line or a test failure never shows it.
#[derive(Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(transparent)]
pub struct Secret(String);

impl Secret {
    pub fn new(value: impl Into<String>) -> Self {
        Self(value.into())
    }

    /// The text itself. Call it only where the secret is really used.
    pub fn expose(&self) -> &str {
        &self.0
    }
}

impl std::str::FromStr for Secret {
    type Err = std::convert::Infallible;

    fn from_str(text: &str) -> Result<Self, Self::Err> {
        Ok(Self::new(text))
    }
}

impl std::fmt::Debug for Secret {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str("<redacted>")
    }
}

/// A point in time: milliseconds since the Unix epoch, UTC.
#[derive(
    Debug,
    Clone,
    Copy,
    Default,
    PartialEq,
    Eq,
    PartialOrd,
    Ord,
    Hash,
    Serialize,
    Deserialize,
    ToSchema,
)]
#[serde(transparent)]
pub struct TimestampMs(pub i64);

impl TimestampMs {
    pub fn now() -> Self {
        let since_epoch = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH);
        Self(since_epoch.map_or(0, |duration| duration.as_millis() as i64))
    }
}

/// How far a running job has got.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct Progress {
    /// Machine name of the current stage, for example `sampling`.
    pub stage: String,
    /// Text for people, in the language the worker was asked for.
    pub label: String,
    /// Current step within the stage; 0 when the stage has no steps.
    pub step: u32,
    /// Number of steps in the stage; 0 when unknown.
    pub total: u32,
    /// Overall completion of the job, from 0.0 to 1.0.
    pub fraction: f32,
}

/// Why something failed, as a stable code for programs and a message for people.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct ErrorInfo {
    pub code: ErrorCode,
    pub message: String,
}

impl ErrorInfo {
    pub fn new(code: ErrorCode, message: impl Into<String>) -> Self {
        Self { code, message: message.into() }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum ErrorCode {
    /// The request does not match the task's parameter schema, or names an unknown task.
    InvalidParams,
    /// Nothing with that identifier exists.
    NotFound,
    /// The request is valid but cannot be honoured in the current state (worker busy, job finished).
    Conflict,
    /// A worker is already running a job or carrying out a management operation.
    Busy,
    /// The task ran out of VRAM or RAM.
    OutOfMemory,
    /// The files of the model are not on this machine, and the task was not allowed to download
    /// them: its `download` parameter says whether it may.
    ModelMissing,
    /// The worker could not be reached, or stopped answering.
    WorkerUnavailable,
    /// The control plane stopped while the job was running.
    Interrupted,
    /// The access gate is on and the request carries no live session: send the access token to
    /// `POST /api/v1/access` first, or the token sent there was wrong.
    Unauthorized,
    /// A request that changes something was sent by a page of another site.
    Forbidden,
    /// Too many wrong access tokens were sent: the next one is not even compared until the
    /// time given in `Retry-After` has passed.
    TooManyAttempts,
    /// Anything else. The message says what.
    Internal,
}

/// Which queue a task waits in. One GPU task runs at a time; CPU tasks do not wait behind it.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize, ToSchema)]
#[serde(rename_all = "snake_case")]
pub enum Lane {
    Gpu,
    Cpu,
}

/// Memory a model occupies, in mebibytes.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct MemoryNeed {
    pub vram_mb: u32,
    pub ram_mb: u32,
}

/// A file produced by a task.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct Artefact {
    /// What the file is for the task, for example `image`, `model` or `preview`.
    pub role: String,
    /// Path relative to the data directory shared by the control plane and the workers.
    pub path: String,
    /// IANA media type, for example `image/png` or `model/gltf-binary`.
    pub media_type: String,
    pub bytes: u64,
}

/// What a task cost, measured by the worker.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize, ToSchema)]
pub struct Measure {
    pub duration_ms: u64,
    pub vram_peak_mb: u32,
    pub ram_peak_mb: u32,
}

/// What a finished task hands back.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize, ToSchema)]
pub struct TaskResult {
    pub artefacts: Vec<Artefact>,
    /// Task-specific facts worth keeping with the result (seed, resolution, face count).
    #[schema(value_type = Object)]
    pub metadata: Map<String, Value>,
    pub measure: Option<Measure>,
}

#[cfg(test)]
mod secret_tests {
    use super::*;

    #[test]
    fn a_secret_hides_itself_in_debug_output_but_not_on_the_wire() {
        let secret = Secret::new("hf_abc");
        assert_eq!(format!("{secret:?}"), "<redacted>");
        assert_eq!(serde_json::to_string(&secret).unwrap(), "\"hf_abc\"");
        assert_eq!(serde_json::from_str::<Secret>("\"hf_abc\"").unwrap().expose(), "hf_abc");
    }
}
