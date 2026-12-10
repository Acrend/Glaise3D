//! What the control plane knows of each worker, and how it talks to them.

use std::sync::RwLock;
use std::time::{Duration, Instant};

use glaise_core::memory::Budget;
use glaise_protocol::api::{Mode, TaskInfo, WorkerInfo};
use glaise_protocol::common::{ErrorCode, ErrorInfo, Secret, TimestampMs};
use glaise_protocol::worker::{
    Accepted, Ack, ConfigRequest, DeleteFilesRequest, FetchRequest, ModelDescriptor, RunRequest,
    TaskDescriptor, WorkerManifest, WorkerStatus, paths,
};
use serde::Serialize;
use serde::de::DeserializeOwned;

use crate::config::WorkerAddress;

/// A configured worker, as last seen.
#[derive(Debug, Clone)]
pub struct Entry {
    pub name: String,
    pub url: String,
    /// Read once, the first time the worker answers.
    pub manifest: Option<WorkerManifest>,
    /// Absent while the worker does not answer.
    pub status: Option<WorkerStatus>,
    /// Since when it has not answered; absent while it answers and before the first attempt.
    pub unreachable_since: Option<Instant>,
    /// When a job was last started on it: the least recently used model leaves memory first.
    pub last_used: TimestampMs,
    /// Effective budget last sent to this worker.
    pub sent_budget: Option<Budget>,
    /// Number of the last change of the Hugging Face token that this worker was told of.
    pub sent_hugging_face: Option<u64>,
    /// The settings (budget, number of the token change) it refused last; absent once it
    /// takes some. A refusal counts only while those are still the settings to send.
    pub settings_refused: Option<(Option<Budget>, u64)>,
    /// Since when it has been unable to take its waiting jobs without a break: silent, or idle
    /// and refusing the current settings. Absent while it can, or is busy with a job.
    pub unavailable_since: Option<Instant>,
    /// The job whose `POST /v1/run` got no answer, until a status read since says whether the
    /// worker took it. Meanwhile the job may be running there: it is not cancelled as a queued
    /// job, and no download or memory move is sent that could replace its result.
    pub unanswered_run: Option<String>,
}

impl Entry {
    /// A worker known by its address, not reached yet.
    fn new(address: &WorkerAddress) -> Self {
        Self {
            name: address.name.clone(),
            url: address.url.clone(),
            manifest: None,
            status: None,
            unreachable_since: None,
            last_used: TimestampMs::default(),
            sent_budget: None,
            sent_hugging_face: None,
            settings_refused: None,
            unavailable_since: None,
            unanswered_run: None,
        }
    }

    pub fn info(&self) -> WorkerInfo {
        WorkerInfo {
            name: self.name.clone(),
            reachable: self.status.is_some(),
            manifest: self.manifest.clone(),
            status: self.status.clone(),
        }
    }

    pub fn task(&self, name: &str) -> Option<&TaskDescriptor> {
        self.manifest.as_ref()?.tasks.iter().find(|task| task.name == name)
    }

    pub fn model(&self, id: &str) -> Option<&ModelDescriptor> {
        self.manifest.as_ref()?.models.iter().find(|model| model.id == id)
    }
}

/// Every configured worker. Locks are held for the time of a copy, never across an `await`.
pub struct Registry {
    entries: RwLock<Vec<Entry>>,
}

impl Registry {
    pub fn new(addresses: &[WorkerAddress]) -> Self {
        let entries = addresses.iter().map(Entry::new).collect();
        Self { entries: RwLock::new(entries) }
    }

    /// Adds a worker started while the control plane runs (its engine was just installed).
    /// One of that name already known is replaced.
    pub fn add(&self, address: &WorkerAddress) {
        let mut entries = self.entries.write().unwrap_or_else(|poisoned| poisoned.into_inner());
        entries.retain(|entry| entry.name != address.name);
        entries.push(Entry::new(address));
    }

    /// Forgets a worker that was stopped for good (its engine is being deleted or installed
    /// again).
    pub fn remove(&self, name: &str) {
        let mut entries = self.entries.write().unwrap_or_else(|poisoned| poisoned.into_inner());
        entries.retain(|entry| entry.name != name);
    }

    pub fn entries(&self) -> Vec<Entry> {
        self.entries.read().unwrap_or_else(|poisoned| poisoned.into_inner()).clone()
    }

    pub fn entry(&self, name: &str) -> Option<Entry> {
        self.entries().into_iter().find(|entry| entry.name == name)
    }

    pub fn update(&self, name: &str, change: impl FnOnce(&mut Entry)) {
        let mut entries = self.entries.write().unwrap_or_else(|poisoned| poisoned.into_inner());
        if let Some(entry) = entries.iter_mut().find(|entry| entry.name == name) {
            change(entry);
        }
    }

    pub fn snapshot(&self) -> Vec<WorkerInfo> {
        self.entries().iter().map(Entry::info).collect()
    }

    /// Every task offered by a worker that has answered at least once.
    pub fn tasks(&self) -> Vec<TaskInfo> {
        let mut tasks = Vec::new();
        for entry in self.entries() {
            for task in entry.manifest.iter().flat_map(|manifest| &manifest.tasks) {
                tasks.push(TaskInfo { worker: entry.name.clone(), task: task.clone() });
            }
        }
        tasks
    }

    pub fn find_task(&self, name: &str) -> Option<TaskInfo> {
        self.tasks().into_iter().find(|info| info.task.name == name)
    }

    /// `demo` as soon as one worker says it fakes its results; `live` only once every worker
    /// has said that it does not. Until then nobody knows: answering `live` would be a guess.
    pub fn mode(&self) -> Mode {
        mode_of(self.entries().iter().map(|entry| entry.manifest.as_ref().map(|m| m.simulated)))
    }
}

/// The mode, from what each worker said about faking its results (`None`: it has not answered).
fn mode_of(simulated: impl Iterator<Item = Option<bool>>) -> Mode {
    let mut everyone_answered = true;
    for answer in simulated {
        match answer {
            Some(true) => return Mode::Demo,
            Some(false) => {}
            None => everyone_answered = false,
        }
    }
    if everyone_answered { Mode::Live } else { Mode::Starting }
}

#[derive(Debug, thiserror::Error)]
pub enum WorkerError {
    /// No answer, or an answer that is not the protocol.
    #[error("the worker cannot be reached: {0}")]
    Unreachable(String),
    /// The worker understood and said no.
    #[error("the worker refused ({status}): {}", error.message)]
    Refused { status: u16, error: ErrorInfo },
}

impl WorkerError {
    /// The error as it is recorded on a job.
    pub fn info(&self) -> ErrorInfo {
        match self {
            Self::Unreachable(reason) => {
                ErrorInfo::new(ErrorCode::WorkerUnavailable, reason.clone())
            }
            Self::Refused { error, .. } => error.clone(),
        }
    }

    /// The error for the log, without what the worker wrote: an answer to a request that
    /// carried a token may quote it.
    pub fn without_details(&self) -> String {
        match self {
            Self::Unreachable(reason) => format!("the worker cannot be reached: {reason}"),
            Self::Refused { status, error } => {
                format!("the worker refused ({status}, {:?})", error.code)
            }
        }
    }

    pub fn is_busy(&self) -> bool {
        matches!(self, Self::Refused { status: 409, .. })
    }
}

/// How long a worker may take to park or unload a model. These two operations answer when the
/// memory has really moved: tens of gigabytes leaving the GPU take seconds, far more than a
/// status request is allowed.
const MEMORY_OPERATION_TIMEOUT: Duration = Duration::from_secs(120);

/// HTTP client of the worker protocol. One per process: it keeps connections open.
#[derive(Clone)]
pub struct WorkerClient {
    http: reqwest::Client,
}

impl WorkerClient {
    pub fn new(timeout: Duration) -> Result<Self, reqwest::Error> {
        Ok(Self { http: reqwest::Client::builder().timeout(timeout).build()? })
    }

    pub async fn manifest(&self, url: &str) -> Result<WorkerManifest, WorkerError> {
        answer(self.http.get(format!("{url}{}", paths::MANIFEST))).await
    }

    pub async fn status(&self, url: &str) -> Result<WorkerStatus, WorkerError> {
        answer(self.http.get(format!("{url}{}", paths::STATUS))).await
    }

    pub async fn run(&self, url: &str, request: &RunRequest) -> Result<Accepted, WorkerError> {
        self.post(url, paths::RUN, Some(request)).await
    }

    /// Sends the limits and the Hugging Face token. A missing token is a message too: the worker
    /// goes back to its environment.
    pub async fn configure(
        &self,
        url: &str,
        budget: Option<Budget>,
        hugging_face_token: Option<Secret>,
    ) -> Result<Ack, WorkerError> {
        // Protocol 1.1 uses absent fields to keep prior limits. Use the highest representable
        // limits when detection was reset and no card has answered yet.
        let budget = budget.unwrap_or(Budget { vram_mb: u32::MAX, ram_mb: u32::MAX });
        let request = ConfigRequest {
            vram_budget_mb: Some(budget.vram_mb),
            ram_budget_mb: Some(budget.ram_mb),
            hugging_face_token,
        };
        self.post(url, paths::CONFIG, Some(&request)).await
    }

    pub async fn fetch(&self, url: &str, request: &FetchRequest) -> Result<Accepted, WorkerError> {
        self.post(url, paths::FETCH, Some(request)).await
    }

    pub async fn delete_files(
        &self,
        url: &str,
        request: &DeleteFilesRequest,
    ) -> Result<Ack, WorkerError> {
        let request = self.http.post(format!("{url}{}", paths::DELETE_FILES)).json(request);
        answer(request.timeout(MEMORY_OPERATION_TIMEOUT)).await
    }

    pub async fn cancel(&self, url: &str) -> Result<Ack, WorkerError> {
        self.post(url, paths::CANCEL, None::<&()>).await
    }

    pub async fn park(&self, url: &str) -> Result<Ack, WorkerError> {
        answer(self.http.post(format!("{url}{}", paths::PARK)).timeout(MEMORY_OPERATION_TIMEOUT))
            .await
    }

    pub async fn unload(&self, url: &str) -> Result<Ack, WorkerError> {
        let request = self.http.post(format!("{url}{}", paths::UNLOAD));
        answer(request.timeout(MEMORY_OPERATION_TIMEOUT)).await
    }

    async fn post<B: Serialize, T: DeserializeOwned>(
        &self,
        url: &str,
        path: &str,
        body: Option<&B>,
    ) -> Result<T, WorkerError> {
        let request = self.http.post(format!("{url}{path}"));
        answer(match body {
            Some(body) => request.json(body),
            None => request,
        })
        .await
    }
}

/// Sends a request and reads the answer the protocol promises: the expected body on success, an
/// [`ErrorInfo`] with an error status otherwise.
async fn answer<T: DeserializeOwned>(request: reqwest::RequestBuilder) -> Result<T, WorkerError> {
    let unreachable = |error: reqwest::Error| WorkerError::Unreachable(error.to_string());
    let response = request.send().await.map_err(unreachable)?;
    let status = response.status();
    if status.is_success() {
        return response.json().await.map_err(unreachable);
    }
    match response.json::<ErrorInfo>().await {
        Ok(error) => Err(WorkerError::Refused { status: status.as_u16(), error }),
        Err(_) => Err(WorkerError::Unreachable(format!("unexpected answer with status {status}"))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_mode_is_not_live_before_every_worker_answered() {
        assert_eq!(mode_of([None, None].into_iter()), Mode::Starting);
        assert_eq!(mode_of([Some(false), None].into_iter()), Mode::Starting);
        assert_eq!(mode_of([Some(false), Some(false)].into_iter()), Mode::Live);
    }

    #[test]
    fn one_simulated_worker_is_enough_for_demo() {
        assert_eq!(mode_of([Some(true), None].into_iter()), Mode::Demo);
        assert_eq!(mode_of([Some(false), Some(true)].into_iter()), Mode::Demo);
    }

    #[test]
    fn without_workers_nothing_is_faked() {
        assert_eq!(mode_of(std::iter::empty()), Mode::Live);
    }
}
