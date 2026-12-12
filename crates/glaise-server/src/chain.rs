//! Chains: the jobs a finished job is followed by.
//!
//! The rule is in [`glaise_core::chain`]. This module carries it out: when a job succeeds, each
//! of its steps becomes a job of its own, given the file it asked for. A step that cannot run
//! (its file is missing, no worker offers its task) is recorded as a failed job, so that the
//! person who asked for the chain sees where it stopped and why.

use glaise_core::chain::{Follower, followers};
use glaise_core::model::{model_param, select_model};
use glaise_protocol::api::{CONTROL_PLANE, Event, Job, JobState, Step};
use glaise_protocol::common::{ErrorCode, ErrorInfo, Lane, TimestampMs};
use serde_json::Value;

use crate::app::App;
use crate::store;

/// A job that waits for its turn, not linked to any other yet.
pub(crate) fn new_job(task: String, params: Value, then: Vec<Step>, worker: String) -> Job {
    // Version 7 identifiers sort by creation time, which keeps files and logs in order.
    let id = uuid::Uuid::now_v7().simple().to_string();
    Job {
        id: id.clone(),
        task,
        params,
        state: JobState::Queued,
        worker,
        progress: None,
        result: None,
        error: None,
        created_at: TimestampMs::now(),
        started_at: None,
        ended_at: None,
        parent: None,
        creation: id,
        source: None,
        then,
    }
}

/// Creates the jobs that follow `finished`, which has just succeeded.
pub(crate) fn continue_after(app: &App, finished: &Job) -> store::Result<()> {
    for follower in followers(finished.result.as_ref(), &finished.then) {
        let job = match (&follower.missing, app.registry.find_task(&follower.task)) {
            (None, Some(offer)) => {
                match select_model(&offer.task, model_param(&offer.task, &follower.params)) {
                    Ok(_) => {
                        let Follower { task, params, then, .. } = follower;
                        // Linked by the file it is given, as a job created by a client would be.
                        let job = new_job(task, params, then, offer.worker);
                        app.store.insert_linked(
                            job,
                            offer.task.lane,
                            offer.task.starts_creation,
                            None,
                        )?
                    }
                    Err(error) => stopped(
                        app,
                        finished,
                        follower,
                        ErrorCode::InvalidParams,
                        error.to_string(),
                    )?,
                }
            }
            (Some(role), _) => {
                let reason = format!("the job before it gave no file of role {role:?}");
                stopped(app, finished, follower, ErrorCode::InvalidParams, reason)?
            }
            (None, None) => {
                let reason = format!("no reachable worker offers the task {:?}", follower.task);
                stopped(app, finished, follower, ErrorCode::WorkerUnavailable, reason)?
            }
        };
        app.announce(Event::Job { job: Box::new(job) });
    }
    app.wake.notify_one();
    Ok(())
}

/// Records a step that cannot run as a failed job of the same line, with the reason.
fn stopped(
    app: &App,
    finished: &Job,
    follower: Follower,
    code: ErrorCode,
    reason: String,
) -> store::Result<Job> {
    // Its steps are dropped with it: nothing follows a job that failed.
    let mut job = new_job(follower.task, follower.params, Vec::new(), CONTROL_PLANE.to_string());
    job.state = JobState::Failed;
    job.error = Some(ErrorInfo::new(code, reason));
    job.ended_at = Some(job.created_at);
    job.parent = Some(finished.id.clone());
    job.creation = finished.creation.clone();
    // The lane only orders waiting jobs, and this one never waits.
    app.store.insert(&job, Lane::Cpu)?;
    Ok(job)
}
