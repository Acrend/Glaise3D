//! Watches one worker process: starts it, starts it again when it stops, stops it when asked.

use std::path::Path;
use std::process::{ExitStatus, Stdio};
use std::time::{Duration, Instant};

use glaise_core::restart::{self, Next, Policy};
use tokio::process::Child;
use tokio::sync::watch;

use super::lifeline::{self, Lifeline};
use super::{WorkerProcess, logs};

/// How long a worker asked to stop is waited for before it is killed.
const STOP_GRACE: Duration = Duration::from_secs(5);

/// Runs `worker` until `stopping` says true (or its sender is gone), or until the restart rule
/// gives the worker up.
pub async fn watch(
    worker: &WorkerProcess,
    lifeline: &Lifeline,
    logs_dir: &Path,
    policy: Policy,
    mut stopping: watch::Receiver<bool>,
) {
    let name = worker.name.as_str();
    let log = logs::path(logs_dir, name);
    let mut failures = 0;
    loop {
        let (ended, ran_for) = match start(worker, lifeline, logs_dir) {
            Ok(mut child) => {
                let started = Instant::now();
                tracing::info!(worker = name, pid = child.id(), log = %log.display(), "worker started");
                // `biased`: when the worker ends just as a stop is asked (a service manager
                // signals every process at once), the stop is seen first and nothing restarts.
                tokio::select! {
                    biased;
                    () = asked_to_stop(&mut stopping) => return stop(name, child).await,
                    status = child.wait() => (how_it_ended(status), started.elapsed()),
                }
            }
            // It never ran: that is a life of no time, however long the attempt took.
            Err(error) => (format!("could not be started: {error}"), Duration::ZERO),
        };
        match restart::after_exit(&policy, failures, ran_for) {
            Next::Restart { after, failures: counted } => {
                failures = counted;
                tracing::warn!(
                    worker = name, %ended, restart_in = ?after,
                    "worker ended by itself: it will be started again"
                );
                tokio::select! {
                    biased;
                    () = asked_to_stop(&mut stopping) => return,
                    () = tokio::time::sleep(after) => {}
                }
            }
            Next::GiveUp => {
                tracing::error!(
                    worker = name, %ended, log = %log.display(),
                    "worker keeps stopping just after its start: it is left stopped"
                );
                return;
            }
        }
    }
}

/// Starts the process, its output going to the log of the worker.
fn start(worker: &WorkerProcess, lifeline: &Lifeline, logs_dir: &Path) -> std::io::Result<Child> {
    let log = logs::open(logs_dir, &worker.name)?;
    let mut command = lifeline.command(worker);
    command
        .stdin(Stdio::null())
        .stdout(log.try_clone()?)
        .stderr(log)
        // A last resort for a supervisor that is dropped without having stopped its worker.
        .kill_on_drop(true);
    let mut child = command.spawn()?;
    if let Err(error) = lifeline.tie(&child) {
        // A worker that nothing ties to the control plane is not left running.
        let _ = child.start_kill();
        return Err(error);
    }
    Ok(child)
}

/// Completes when the launcher asks every worker to stop. A launcher that is gone asks too.
async fn asked_to_stop(stopping: &mut watch::Receiver<bool>) {
    let _ = stopping.wait_for(|stop| *stop).await;
}

async fn stop(name: &str, mut child: Child) {
    lifeline::ask_to_stop(&mut child);
    match tokio::time::timeout(STOP_GRACE, child.wait()).await {
        Ok(Ok(status)) => tracing::info!(worker = name, %status, "worker stopped"),
        Ok(Err(error)) => {
            tracing::warn!(worker = name, %error, "the end of the worker could not be read");
        }
        Err(_) => {
            tracing::warn!(worker = name, "worker did not stop when asked: killing it");
            // Bounded too: a process stuck in the kernel may take long to die, and the control
            // plane must still end. Linux kills what is left when it does (see `lifeline`).
            match tokio::time::timeout(STOP_GRACE, child.kill()).await {
                Ok(Ok(())) => {}
                Ok(Err(error)) => {
                    tracing::error!(worker = name, %error, "worker could not be killed");
                }
                Err(_) => tracing::error!(worker = name, "worker is still there after a kill"),
            }
        }
    }
}

fn how_it_ended(status: std::io::Result<ExitStatus>) -> String {
    match status {
        // `ExitStatus` prints the exit code, or the signal that ended the process.
        Ok(status) => status.to_string(),
        Err(error) => format!("its end could not be read: {error}"),
    }
}
