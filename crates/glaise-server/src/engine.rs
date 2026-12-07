//! The loop that makes jobs advance.
//!
//! Every turn does three things, in this order:
//!
//! 1. ask each worker for its status;
//! 2. bring running jobs up to date with what their worker reports;
//! 3. start the waiting jobs that may start, after making room in memory for their model.
//!
//! Workers are polled, not listened to: a job that outlives a restart of the control plane is
//! simply found again at the next turn. What *may* happen is decided by `glaise-core`; this
//! module only gathers the facts and carries the decisions out.

use std::sync::Arc;
use std::time::{Duration, Instant};

use futures_util::future::join_all;
use glaise_core::job::{JobEvent, transition};
use glaise_core::memory::{Action, Holder, job_need, make_room, planned_params, working_need};
use glaise_core::model::{model_param, select_model};
use glaise_core::schedule::{Slot, next_to_start};
use glaise_protocol::api::{Event, Job, JobState, WorkerInfo};
use glaise_protocol::common::{ErrorCode, ErrorInfo, Lane, Progress, TimestampMs};
use glaise_protocol::worker::{
    ModelDescriptor, PROTOCOL, RunRequest, TaskDescriptor, WorkerJob, WorkerJobKind,
    WorkerJobState, WorkerManifest, WorkerStatus,
};

use crate::app::App;
use crate::chain;
use crate::config::JOBS_DIR;
use crate::management::{Operation, start_operation};
use crate::store;
use crate::workers::{Entry, WorkerClient, WorkerError};

/// Runs until its task is aborted.
pub async fn run(app: Arc<App>) {
    loop {
        if let Err(error) = turn(&app).await {
            tracing::error!(%error, "the engine could not complete its turn");
        }
        tokio::select! {
            () = app.wake.notified() => {}
            () = tokio::time::sleep(app.config.poll_interval()) => {}
        }
    }
}

async fn turn(app: &Arc<App>) -> store::Result<()> {
    let _turn = app.turn.lock().await;
    refresh_workers(app).await;
    sync_budget(app).await;
    track_availability(app);
    follow_running_jobs(app)?;
    start_waiting_jobs(app).await
}

// ─── 1. Workers ──────────────────────────────────────────────────────────────

pub(crate) async fn refresh_workers(app: &App) {
    let before = without_jobs(app.registry.snapshot());
    let entries = app.registry.entries();
    let answers = join_all(entries.iter().map(|entry| ask(&app.client, entry))).await;

    for (entry, answer) in entries.iter().zip(answers) {
        app.registry.update(&entry.name, |entry| match answer {
            Ok((manifest, status)) => {
                if entry.status.is_none() {
                    tracing::info!(worker = %entry.name, url = %entry.url, "worker reachable");
                }
                entry.manifest = Some(manifest);
                entry.status = Some(status);
                entry.unreachable_since = None;
                // This status says whether the worker took the run: the job is adopted or sent
                // again in this turn.
                entry.unanswered_run = None;
            }
            Err(error) => {
                if entry.unreachable_since.is_none() {
                    tracing::warn!(worker = %entry.name, url = %entry.url, %error, "worker unreachable");
                    entry.unreachable_since = Some(Instant::now());
                }
                entry.status = None;
                entry.sent_budget = None;
                entry.sent_hugging_face = None;
                entry.settings_refused = None;
            }
        });
    }

    let detection = |app: &App| {
        let memory = app.memory();
        (memory.budget(), memory.hardware())
    };
    let detected_before = detection(app);
    app.memory().observe(&app.registry.entries(), Instant::now());
    let after = app.registry.snapshot();
    // A detection taken now changes what `GET /system` answers even when no worker changed: the
    // interface reads it again on this event.
    if without_jobs(after.clone()) != before || detection(app) != detected_before {
        app.announce(Event::Workers { workers: after });
    }
}

/// Apply new limits to idle workers, and retry after a transient worker error.
async fn sync_budget(app: &App) {
    let budget = app.memory().budget().map(|(budget, _)| budget);
    let (change, token) = app.hugging_face.for_workers();
    let entries = app.registry.entries();
    let pending = entries.iter().filter(|entry| {
        (entry.sent_budget != budget || entry.sent_hugging_face != Some(change))
            && entry.status.as_ref().is_some_and(|status| !status.busy)
            && !app.moving_models.contains(&entry.name)
    });
    join_all(pending.map(|entry| {
        let token = token.clone();
        async move {
            match app.client.configure(&entry.url, budget, token).await {
                Ok(_) => app.registry.update(&entry.name, |entry| {
                    entry.sent_budget = budget;
                    entry.sent_hugging_face = Some(change);
                    entry.settings_refused = None;
                }),
                Err(error) => {
                    let error = error.without_details();
                    tracing::warn!(worker = %entry.name, %error, "could not configure the worker");
                    app.registry.update(&entry.name, |entry| {
                        entry.settings_refused = Some((budget, change));
                    });
                }
            }
        }
    }))
    .await;
}

/// Starts or ends, for each worker, the period during which it cannot take its waiting jobs.
///
/// One period covers both ways a worker fails them, so that a worker that alternates between
/// them is not given a new grace each time: it does not answer, or it answers, is idle, and
/// refused the settings it must have (the budget and the token) at its last attempt. The period
/// ends when it is busy with a job or holds the current settings, and also while other
/// settings are on their way to it.
fn track_availability(app: &App) {
    let settings =
        (app.memory().budget().map(|(budget, _)| budget), app.hugging_face.for_workers().0);
    for entry in app.registry.entries() {
        app.registry.update(&entry.name, |entry| {
            let unavailable = match &entry.status {
                None => true,
                Some(status) => !status.busy && entry.settings_refused == Some(settings),
            };
            if !unavailable {
                entry.unavailable_since = None;
            } else if entry.unavailable_since.is_none() {
                entry.unavailable_since = Some(Instant::now());
            }
        });
    }
}

/// Tells every reachable worker about the Hugging Face token right now, busy or not: a download
/// that has just been refused for want of a token is retried by the user within seconds. A worker
/// that does not answer is told by [`sync_budget`] when it is back.
pub(crate) async fn send_hugging_face_token(app: &App) {
    let budget = app.memory().budget().map(|(budget, _)| budget);
    let (change, token) = app.hugging_face.for_workers();
    let reachable: Vec<Entry> =
        app.registry.entries().into_iter().filter(|entry| entry.status.is_some()).collect();
    join_all(reachable.iter().map(|entry| {
        let token = token.clone();
        async move {
            match app.client.configure(&entry.url, budget, token).await {
                Ok(_) => app.registry.update(&entry.name, |entry| {
                    entry.sent_budget = budget;
                    entry.sent_hugging_face = Some(change);
                    entry.settings_refused = None;
                }),
                Err(error) => {
                    let error = error.without_details();
                    tracing::warn!(worker = %entry.name, %error, "could not send the token");
                    app.registry.update(&entry.name, |entry| {
                        entry.settings_refused = Some((budget, change));
                    });
                }
            }
        }
    }))
    .await;
}

/// The manifest and the current status of a worker.
///
/// The manifest is asked for at the first contact and again after every absence: a worker that
/// went away may come back as another version, with other tasks or other memory figures. While
/// it keeps answering, what it offers cannot change, and one request per turn is enough.
async fn ask(
    client: &WorkerClient,
    entry: &Entry,
) -> Result<(WorkerManifest, WorkerStatus), WorkerError> {
    let manifest = match &entry.manifest {
        Some(manifest) if entry.status.is_some() => manifest.clone(),
        _ => {
            let manifest = client.manifest(&entry.url).await?;
            if manifest.protocol.major != PROTOCOL.major {
                return Err(WorkerError::Unreachable(format!(
                    "it speaks worker protocol {}.{}, this control plane speaks {}.x",
                    manifest.protocol.major, manifest.protocol.minor, PROTOCOL.major
                )));
            }
            manifest
        }
    };
    Ok((manifest, client.status(&entry.url).await?))
}

/// Fetch progress travels with workers, since downloads are outside the creation queue.
/// Driver-wide free memory fluctuates independently of the frozen budget and worker placement.
fn without_jobs(mut workers: Vec<WorkerInfo>) -> Vec<WorkerInfo> {
    for status in workers.iter_mut().filter_map(|worker| worker.status.as_mut()) {
        if status.job.as_ref().is_some_and(|job| job.kind != WorkerJobKind::Fetch) {
            status.job = None;
        }
        if let Some(gpu) = status.memory.as_mut().and_then(|memory| memory.gpu.as_mut()) {
            gpu.vram_free_mb = 0;
        }
    }
    workers
}

// ─── 2. Running jobs ─────────────────────────────────────────────────────────

fn follow_running_jobs(app: &App) -> store::Result<()> {
    for (mut job, _lane) in app.store.active()? {
        if job.state == JobState::Queued && !adopt(app, &mut job)? {
            continue;
        }
        let Some(entry) = app.registry.entry(&job.worker) else {
            let gone =
                ErrorInfo::new(ErrorCode::WorkerUnavailable, "its worker is no longer configured");
            finish(app, &mut job, JobEvent::Fail, Some(gone))?;
            continue;
        };
        let Some(status) = &entry.status else {
            let silence = entry.unreachable_since.map_or(Duration::ZERO, |since| since.elapsed());
            if silence > app.config.worker_grace() {
                let silent =
                    ErrorInfo::new(ErrorCode::WorkerUnavailable, "its worker stopped answering");
                finish(app, &mut job, JobEvent::Fail, Some(silent))?;
            }
            continue;
        };
        let Some(reported) = status.job.as_ref().filter(|reported| reported.id == job.id) else {
            let lost = "its worker no longer knows this job: the worker was probably restarted";
            finish(
                app,
                &mut job,
                JobEvent::Interrupt,
                Some(ErrorInfo::new(ErrorCode::Interrupted, lost)),
            )?;
            continue;
        };
        match reported.state {
            WorkerJobState::Running => {
                if job.progress.as_ref() != Some(&reported.progress) {
                    job.progress = Some(reported.progress.clone());
                    app.record(&job)?;
                }
            }
            WorkerJobState::Succeeded => {
                job.result = reported.result.clone();
                finish(app, &mut job, JobEvent::Succeed, None)?;
            }
            WorkerJobState::Failed => {
                let unexplained =
                    || ErrorInfo::new(ErrorCode::Internal, "the worker gave no reason");
                finish(
                    app,
                    &mut job,
                    JobEvent::Fail,
                    Some(reported.error.clone().unwrap_or_else(unexplained)),
                )?;
            }
            WorkerJobState::Cancelled => finish(app, &mut job, JobEvent::Cancel, None)?,
        }
    }
    Ok(())
}

/// Takes as started a queued job that its worker reports.
///
/// The worker accepted it, but its answer to `POST /v1/run` came after the timeout, so the job
/// stayed queued. Sending it again would run it twice over the same folder, and cancelling it
/// as a queued job would leave the worker running it outside the memory plan. From now on it
/// is followed like any running job, in the same turn.
fn adopt(app: &App, job: &mut Job) -> store::Result<bool> {
    let Some(entry) = app.registry.entry(&job.worker) else { return Ok(false) };
    let Some(reported) = reported_run(&entry, &job.id) else { return Ok(false) };
    let Ok(state) = transition(job.state, JobEvent::Start) else { return Ok(false) };
    tracing::info!(job = %job.id, worker = %entry.name, "the worker runs a job it was sent before its answer came: adopted");
    job.state = state;
    job.started_at = Some(reported.started_at);
    job.progress = Some(reported.progress.clone());
    app.registry.update(&entry.name, |entry| entry.last_used = reported.started_at);
    app.record(job)?;
    Ok(true)
}

/// Settles a queued job whose run got no answer, before it is cancelled: asks the workers
/// again and adopts the job if its worker took it. `false` when the worker still cannot say, so
/// that the job may be running there.
pub(crate) async fn settle_unanswered_run(app: &App, job: &mut Job) -> store::Result<bool> {
    if job.state != JobState::Queued || !run_unanswered(app, job) {
        return Ok(true);
    }
    refresh_workers(app).await;
    if run_unanswered(app, job) {
        return Ok(false);
    }
    adopt(app, job)?;
    Ok(true)
}

fn run_unanswered(app: &App, job: &Job) -> bool {
    app.registry
        .entry(&job.worker)
        .is_some_and(|entry| entry.unanswered_run.as_deref() == Some(job.id.as_str()))
}

/// The run of job `id`, when the last status of the worker reports it.
fn reported_run<'a>(entry: &'a Entry, id: &str) -> Option<&'a WorkerJob> {
    let reported = entry.status.as_ref()?.job.as_ref()?;
    (reported.id == id && reported.kind == WorkerJobKind::Run).then_some(reported)
}

/// Moves a job to a final state and records it.
pub(crate) fn finish(
    app: &App,
    job: &mut Job,
    event: JobEvent,
    error: Option<ErrorInfo>,
) -> store::Result<()> {
    match transition(job.state, event) {
        Ok(state) => {
            let _handoff = app.handoff();
            job.state = state;
            job.error = error;
            job.progress = None;
            job.ended_at = Some(TimestampMs::now());
            app.record(job)?;
            if state == JobState::Succeeded { chain::continue_after(app, job) } else { Ok(()) }
        }
        Err(impossible) => {
            tracing::error!(job = %job.id, %impossible, "ignored an impossible change of job state");
            Ok(())
        }
    }
}

// ─── 3. Waiting jobs ─────────────────────────────────────────────────────────

async fn start_waiting_jobs(app: &Arc<App>) -> store::Result<()> {
    give_up_on_unavailable_workers(app)?;
    let queue = app.store.active()?;
    let slots = |state: JobState| -> Vec<Slot<'_>> {
        let in_state = queue.iter().filter(move |(job, _)| job.state == state);
        in_state
            .map(|(job, lane): &(Job, Lane)| Slot {
                job: &job.id,
                worker: &job.worker,
                lane: *lane,
            })
            .collect()
    };
    let starting = next_to_start(&slots(JobState::Queued), &slots(JobState::Running));

    for (job, _lane) in queue.iter().filter(|(job, _)| starting.contains(&job.id.as_str())) {
        start(app, job.clone()).await?;
    }
    Ok(())
}

/// Fails every waiting job whose worker has been unable to take it for longer than the grace of
/// a running job. The oldest waiting GPU job holds the GPU line until it starts, so such a job
/// would hold every GPU job behind it for ever. All of them go at once, before the jobs to start
/// are chosen: a backlog of a dead worker must not drain one job per turn.
fn give_up_on_unavailable_workers(app: &App) -> store::Result<()> {
    let grace = app.config.worker_grace();
    let queued = app.store.active()?.into_iter().filter(|(job, _)| job.state == JobState::Queued);
    for (mut job, _lane) in queued {
        let Some(entry) = app.registry.entry(&job.worker) else { continue };
        if !entry.unavailable_since.is_some_and(|since| since.elapsed() > grace) {
            continue;
        }
        // A fixed text: what a worker answers to its settings may quote the token.
        let message = if entry.status.is_none() {
            "its worker stopped answering"
        } else {
            "its worker refuses its settings: see the log of the control plane"
        };
        let unavailable = ErrorInfo::new(ErrorCode::WorkerUnavailable, message);
        finish(app, &mut job, JobEvent::Fail, Some(unavailable))?;
    }
    Ok(())
}

/// Hands a job to its worker. A job that cannot start yet is left in the queue for the next turn.
async fn start(app: &Arc<App>, mut job: Job) -> store::Result<()> {
    let Some(entry) = app.registry.entry(&job.worker) else {
        let gone =
            ErrorInfo::new(ErrorCode::WorkerUnavailable, "its worker is no longer configured");
        return finish(app, &mut job, JobEvent::Fail, Some(gone));
    };
    // Jobs wait for every worker operation, including downloads and memory moves.
    if entry.status.as_ref().is_none_or(|status| status.busy)
        || app.moving_models.contains(&entry.name)
        || entry.sent_budget != app.memory().budget().map(|(budget, _)| budget)
        || entry.sent_hugging_face != Some(app.hugging_face.for_workers().0)
    {
        return Ok(());
    }
    let Some(task) = entry.task(&job.task) else {
        let withdrawn =
            ErrorInfo::new(ErrorCode::InvalidParams, "its worker no longer offers this task");
        return finish(app, &mut job, JobEvent::Fail, Some(withdrawn));
    };

    let model = match select_model(task, model_param(task, &job.params)) {
        Ok(model) => model,
        Err(error) => {
            let invalid = ErrorInfo::new(ErrorCode::InvalidParams, error.to_string());
            return finish(app, &mut job, JobEvent::Fail, Some(invalid));
        }
    };
    // The worker loads its model by itself when the job starts; our part is to make room first.
    let params = planned_params(&job.params, &task.params_schema);
    match make_room_for(app, &entry, model.and_then(|id| entry.model(id)), &params) {
        Ok(()) => {}
        Err(Blocked::Wait) => return Ok(()),
        Err(Blocked::Refuse(error)) => return finish(app, &mut job, JobEvent::Fail, Some(error)),
    }

    let supports_choice = entry.manifest.as_ref().is_some_and(|m| m.protocol.minor >= 3);
    let request = run_request(&job, task, model.filter(|_| supports_choice));
    match app.client.run(&entry.url, &request).await {
        Ok(_accepted) => {
            let now = TimestampMs::now();
            job.state = JobState::Running;
            job.started_at = Some(now);
            job.progress = Some(Progress::default());
            app.registry.update(&entry.name, |entry| entry.last_used = now);
            app.record(&job)
        }
        Err(error) if error.is_busy() => Ok(()),
        // No answer: the worker may have taken the job all the same. The next status says.
        Err(WorkerError::Unreachable(_)) => {
            app.registry.update(&entry.name, |entry| entry.unanswered_run = Some(job.id.clone()));
            Ok(())
        }
        Err(refusal) => finish(app, &mut job, JobEvent::Fail, Some(refusal.info())),
    }
}

fn run_request(job: &Job, task: &TaskDescriptor, model: Option<&str>) -> RunRequest {
    let mut params = job.params.clone();
    if let Some(fields) = params.as_object_mut() {
        if model_param(task, &job.params).is_some() {
            fields.remove("model");
        }
        if task.name == "rig.generate" {
            // Translate the GLB input to the name declared by this rigger.
            if task.params_schema["properties"].get("source_model").is_some() {
                if let Some(source) = fields.remove("model") {
                    fields.insert("source_model".into(), source);
                }
            } else if let Some(source) = fields.remove("source_model") {
                fields.insert("model".into(), source);
            }
        }
    }
    RunRequest {
        job_id: job.id.clone(),
        task: job.task.clone(),
        model: model.map(str::to_owned),
        params,
        output_dir: format!("{JOBS_DIR}/{}", job.id),
    }
}

/// Why a job cannot start right now.
enum Blocked {
    /// Try again at the next turn.
    Wait,
    /// It never will: fail the job with this explanation.
    Refuse(ErrorInfo),
}

/// Asks other workers to park or unload their model until the chosen model fits the budget,
/// with what a job of these parameters needs.
///
/// Moving a model out of the GPU takes a worker seconds, sometimes tens of seconds. The orders
/// are therefore sent from tasks of their own and the job waits in the queue meanwhile: the
/// engine's turn ends at once, so cancelling a job or queuing another is never held up by a
/// model on the move. When an order is answered the engine is woken, sees the new placement at
/// its next poll of the workers, and plans again.
fn make_room_for(
    app: &Arc<App>,
    entry: &Entry,
    model: Option<&ModelDescriptor>,
    params: &serde_json::Value,
) -> Result<(), Blocked> {
    let Some(model) = model else { return Ok(()) };
    let Some((budget, _)) = app.memory().budget() else {
        // A card is known but its reading waits for the workers to be idle: planning without
        // it would start the model beside whatever is on the card.
        return if app.memory().awaits_detection() { Err(Blocked::Wait) } else { Ok(()) };
    };
    let (full, reduced) = job_need(model, params);
    let refused = |too_big: glaise_core::memory::DoesNotFit| {
        let mut message = too_big.to_string();
        if reduced.is_some() {
            message.push_str(&format!(
                " in reduced mode; full mode needs {} MB of VRAM and {} MB of RAM",
                full.vram_mb, full.ram_mb
            ));
        }
        Blocked::Refuse(ErrorInfo::new(ErrorCode::OutOfMemory, message))
    };
    let need = working_need(full, reduced, budget).map_err(refused)?;
    let orders = make_room(need, &holders(app, &entry.name), budget).map_err(refused)?;
    if orders.is_empty() {
        return Ok(());
    }

    for order in orders {
        let (name, operation) = match order {
            Action::Park(name) => (name, Operation::Park),
            Action::Unload(name) => (name, Operation::Unload),
        };
        if let Some(other) = app.registry.entry(&name) {
            // The same reservation and busy checks apply to manual and planned moves.
            let _ = start_operation(app, other, operation);
        }
    }
    Err(Blocked::Wait)
}

/// The models the other workers hold, as the memory planner wants them.
fn holders(app: &App, except: &str) -> Vec<Holder> {
    let others = app.registry.entries().into_iter().filter(|entry| entry.name != except);
    others
        .filter_map(|entry| {
            let status = entry.status.as_ref()?;
            let held = &status.model;
            let model = entry.model(held.id.as_deref()?)?;
            let mut memory = entry
                .sent_budget
                .and_then(|budget| working_need(model.memory, model.reduced_memory, budget).ok())
                .unwrap_or(model.memory);
            if let Some(reported) = &status.memory {
                // A resident model may still have the placement it chose under an older budget.
                memory.vram_mb = memory.vram_mb.max(reported.vram_used_mb);
                memory.ram_mb = memory.ram_mb.max(reported.ram_used_mb);
            }
            Some(Holder {
                worker: entry.name.clone(),
                placement: held.placement,
                memory,
                parked_ram_mb: model.parked_ram_mb,
                last_used: entry.last_used,
            })
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn run_request_translates_model_choice_and_the_riggers_glb_input() {
        let mut task: TaskDescriptor = serde_json::from_value(json!({
            "name": "rig.generate", "title": "Rig a model", "lane": "gpu",
            "model": "skintokens", "params_schema": {
                "properties": {"model": {"type": "string"}}
            }
        }))
        .unwrap();
        let path = "jobs/shape/model.glb";
        let job = chain::new_job(
            task.name.clone(),
            json!({"model": "skintokens", "source_model": path}),
            Vec::new(),
            "rig".into(),
        );
        let legacy = serde_json::to_value(run_request(&job, &task, None)).unwrap();
        assert!(legacy.get("model").is_none());
        assert_eq!(legacy["params"], json!({"model": path}));

        task.models = vec!["skintokens".into(), "unirig".into()];
        task.params_schema = json!({"properties": {"source_model": {"type": "string"}}});
        let modern = serde_json::to_value(run_request(&job, &task, Some("skintokens"))).unwrap();
        assert_eq!(modern["model"], "skintokens");
        assert_eq!(modern["params"], json!({"source_model": path}));
        assert_eq!(job.params["model"], "skintokens");
    }
}
