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
        let started = Instant::now();
        let ended = match start(worker, lifeline, logs_dir) {
            Ok(mut child) => {
                tracing::info!(worker = name, pid = child.id(), log = %log.display(), "worker started");
                tokio::select! {
                    status = child.wait() => how_it_ended(status),
                    () = asked_to_stop(&mut stopping) => return stop(name, child).await,
                }
            }
            Err(error) => format!("could not be started: {error}"),
        };
        match restart::after_exit(&policy, failures, started.elapsed()) {
            Next::Restart { after, failures: counted } => {
                failures = counted;
                tracing::warn!(
                    worker = name, %ended, restart_in = ?after,
                    "worker ended by itself: it will be started again"
                );
                tokio::select! {
                    () = tokio::time::sleep(after) => {}
                    () = asked_to_stop(&mut stopping) => return,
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
    command.spawn()
}

/// Completes when the launcher asks every worker to stop. A launcher that is gone asks too.
async fn asked_to_stop(stopping: &mut watch::Receiver<bool>) {
    let _ = stopping.wait_for(|stop| *stop).await;
}

async fn stop(name: &str, mut child: Child) {
    lifeline::ask_to_stop(&mut child);
    if tokio::time::timeout(STOP_GRACE, child.wait()).await.is_ok() {
        tracing::info!(worker = name, "worker stopped");
    } else {
        tracing::warn!(worker = name, "worker did not stop when asked: killed");
        let _ = child.kill().await;
    }
}

fn how_it_ended(status: std::io::Result<ExitStatus>) -> String {
    match status {
        // `ExitStatus` prints the exit code, or the signal that ended the process.
        Ok(status) => status.to_string(),
        Err(error) => format!("its end could not be read: {error}"),
    }
}
