//! The engines of the workers, installed and deleted from the interface (ADR 0063).
//!
//! Only with `--launch local`: the control plane then starts its real workers from engines of
//! this machine. An engine is installed by `glaise_engines`, the Python installer shipped with
//! the code of the workers, which uv runs; this module runs it, follows the steps it prints, and
//! starts the worker once it is done. What makes an engine installed, outdated or failed is read
//! from its folder (`glaise_core::engines` decides); nothing about engines is stored elsewhere.
//!
//! Not to be confused with [`crate::engine`], the loop that runs jobs.

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::Arc;

use axum::extract::{Path as UrlPath, State};
use axum::http::StatusCode;
use axum::{Json, Router};
use glaise_core::engines::{self as rules, Facts, Refusal};
use glaise_protocol::api::{ApiError, EngineInfo, EngineProgress, EngineState, Engines, Event};
use glaise_protocol::common::ErrorCode;
use serde::Deserialize;
use tokio::io::{AsyncBufReadExt, BufReader};

use crate::VERSION;
use crate::api::Failure;
use crate::app::App;
use crate::launcher::local::{self, Places, ROLES};
use crate::launcher::{LOGS_DIR, Workers};

/// The engines of this control plane, and the installations under way.
pub struct EngineManager {
    places: Places,
    uv: PathBuf,
    workers: Workers,
    driver: Option<String>,
    /// Installations under way, with their last step; and why the last one of a worker could
    /// not even start (the installer then leaves nothing to read).
    under_way: std::sync::Mutex<UnderWay>,
}

#[derive(Default)]
struct UnderWay {
    installing: HashMap<String, Option<EngineProgress>>,
    could_not_start: HashMap<String, String>,
}

/// `installed.json`, as far as the control plane reads it.
#[derive(Deserialize)]
struct Installed {
    #[serde(default)]
    bytes: Option<u64>,
}

/// `failed.json`.
#[derive(Deserialize)]
struct Failed {
    #[serde(default)]
    error: String,
}

/// A line the installer prints on its standard output.
#[derive(Deserialize)]
struct Told {
    step: Option<u32>,
    steps: Option<u32>,
    label: Option<String>,
}

impl EngineManager {
    pub fn new(places: Places, uv: PathBuf, workers: Workers) -> Self {
        let driver = std::fs::read_to_string("/proc/driver/nvidia/version")
            .ok()
            .and_then(|text| rules::driver_version(&text));
        Self { places, uv, workers, driver, under_way: std::sync::Mutex::default() }
    }

    fn under_way(&self) -> std::sync::MutexGuard<'_, UnderWay> {
        self.under_way.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    fn driver_supported(&self) -> bool {
        self.driver.as_deref().is_some_and(rules::driver_supported)
    }

    /// What the interface shows: every engine, in the order of the stages.
    pub fn snapshot(&self) -> Engines {
        Engines {
            driver: self.driver.clone(),
            driver_supported: self.driver_supported(),
            driver_minimum: rules::MINIMUM_DRIVER,
            engines: ROLES.iter().map(|role| self.info(role)).collect(),
        }
    }

    fn info(&self, role: &str) -> EngineInfo {
        let folder = self.places.engines.join(role);
        let installed: Option<Installed> = read_json(&folder.join(local::INSTALLED));
        let failed: Option<Failed> = read_json(&folder.join("failed.json"));
        let (installing, could_not_start) = {
            let under_way = self.under_way();
            (under_way.installing.get(role).cloned(), under_way.could_not_start.get(role).cloned())
        };
        let facts = Facts {
            complete: installed.is_some(),
            current: installed.is_some()
                && locks_current(&folder.join("locks"), &self.places.workers),
            failure: could_not_start.or(failed.map(|failed| failed.error)),
            installing: installing.clone(),
        };
        let state = rules::state(&facts);
        EngineInfo {
            worker: role.to_owned(),
            state,
            gpu: !rules::CPU_ONLY.contains(&role),
            disk_mb: installed
                .and_then(|installed| installed.bytes)
                .map(|bytes| bytes.div_ceil(1 << 20)),
            progress: installing.flatten(),
            error: if state == EngineState::Failed { facts.failure } else { None },
        }
    }
}

/// Whether each lock file the engine was installed from (copied under `locks/`, at the path it
/// has in the workers folder) is the one of this version of Glaise3D.
fn locks_current(copies: &Path, workers: &Path) -> bool {
    let mut found = false;
    let mut pending = vec![copies.to_path_buf()];
    while let Some(folder) = pending.pop() {
        let Ok(entries) = std::fs::read_dir(&folder) else { return false };
        for entry in entries.flatten() {
            let path = entry.path();
            if path.is_dir() {
                pending.push(path);
                continue;
            }
            let Ok(relative) = path.strip_prefix(copies) else { return false };
            match (std::fs::read(&path), std::fs::read(workers.join(relative))) {
                (Ok(copy), Ok(current)) if copy == current => found = true,
                _ => return false,
            }
        }
    }
    found
}

fn read_json<T: for<'de> Deserialize<'de>>(path: &Path) -> Option<T> {
    serde_json::from_str(&std::fs::read_to_string(path).ok()?).ok()
}

pub(crate) fn routes() -> Router<Arc<App>> {
    use axum::routing::{delete, post};
    Router::new()
        .route("/api/v1/engines/{worker}/install", post(install))
        .route("/api/v1/engines/{worker}", delete(remove))
}

fn manager(app: &App) -> Result<&EngineManager, Failure> {
    app.engines.get().ok_or_else(|| {
        Failure::new(
            StatusCode::CONFLICT,
            ErrorCode::Conflict,
            "this control plane does not start its workers from engines (--launch local)",
        )
    })
}

fn known(worker: &str) -> Result<(), Failure> {
    if ROLES.contains(&worker) {
        Ok(())
    } else {
        Err(Failure::new(StatusCode::NOT_FOUND, ErrorCode::NotFound, "no such engine"))
    }
}

fn refused(refusal: Refusal) -> Failure {
    Failure::new(StatusCode::CONFLICT, ErrorCode::Conflict, refusal.to_string())
}

fn announce(app: &App, manager: &EngineManager) {
    app.announce(Event::Engines { engines: manager.snapshot() });
}

/// Install the engine of a worker, or bring it up to date. Follow it in the engines of the
/// system information and in the event stream; the worker starts once it is done.
#[utoipa::path(
    post, path = "/api/v1/engines/{worker}/install", tag = "system",
    params(("worker" = String, Path, description = "Worker name")),
    responses(
        (status = 202, body = Engines),
        (status = 404, description = "Unknown engine", body = ApiError),
        (status = 409, description = "Engines are not managed here, one is being installed, or the NVIDIA driver cannot run it", body = ApiError),
    )
)]
pub(crate) async fn install(
    State(app): State<Arc<App>>,
    UrlPath(worker): UrlPath<String>,
) -> Result<(StatusCode, Json<Engines>), Failure> {
    let manager = manager(&app)?;
    known(&worker)?;
    {
        // Checked and marked under one lock: two clicks start one installation.
        let info = manager.info(&worker);
        let mut under_way = manager.under_way();
        rules::may_install(info.state, info.gpu, manager.driver_supported()).map_err(refused)?;
        under_way.installing.insert(worker.clone(), None);
        under_way.could_not_start.remove(&worker);
    }
    announce(&app, manager);
    tokio::spawn(run_installation(Arc::clone(&app), worker));
    Ok((StatusCode::ACCEPTED, Json(manager.snapshot())))
}

/// Delete the engine of a worker, which is stopped first. Refused while it runs a job.
#[utoipa::path(
    delete, path = "/api/v1/engines/{worker}", tag = "system",
    params(("worker" = String, Path, description = "Worker name")),
    responses(
        (status = 200, body = Engines),
        (status = 404, description = "Unknown engine", body = ApiError),
        (status = 409, description = "Engines are not managed here, it is being installed, absent, or its worker is busy", body = ApiError),
        (status = 500, description = "The engine could not be deleted", body = ApiError),
    )
)]
pub(crate) async fn remove(
    State(app): State<Arc<App>>,
    UrlPath(worker): UrlPath<String>,
) -> Result<Json<Engines>, Failure> {
    let manager = manager(&app)?;
    known(&worker)?;
    rules::may_delete(manager.info(&worker).state).map_err(refused)?;
    if app.registry.entry(&worker).and_then(|entry| entry.status).is_some_and(|status| status.busy)
    {
        return Err(Failure::new(StatusCode::CONFLICT, ErrorCode::Busy, "the worker is busy"));
    }
    stop_worker(&app, manager, &worker).await;
    if let Err(error) = delete_engine(&manager.places.engines, &manager.uv, &worker).await {
        tracing::error!(worker, %error, "the engine could not be deleted");
        announce(&app, manager);
        return Err(Failure::new(
            StatusCode::INTERNAL_SERVER_ERROR,
            ErrorCode::Internal,
            "the engine could not be deleted, see the server log",
        ));
    }
    manager.under_way().could_not_start.remove(&worker);
    announce(&app, manager);
    Ok(Json(manager.snapshot()))
}

/// Where uv keeps what the engines share, below the engines folder (see `glaise_engines`).
const SHARED: [&str; 3] = [".uv-cache", ".python", ".downloads"];

/// Deletes the folder of an engine. Its packages leave the disk once no other engine links to
/// them: all at once when it was the last engine, else by `uv cache prune`, let run in the
/// background since it waits for any installation under way to end.
async fn delete_engine(engines: &Path, uv_program: &Path, worker: &str) -> std::io::Result<()> {
    remove_folder(&engines.join(worker)).await?;
    if !ROLES.iter().any(|role| engines.join(role).exists()) {
        for shared in SHARED {
            remove_folder(&engines.join(shared)).await?;
        }
        return Ok(());
    }
    let mut prune = uv(engines, uv_program);
    prune.args(["cache", "prune"]).stdout(Stdio::null()).stderr(Stdio::null());
    tokio::spawn(async move {
        if !prune.status().await.is_ok_and(|status| status.success()) {
            tracing::warn!("uv could not prune the cache of the engines");
        }
    });
    Ok(())
}

async fn remove_folder(folder: &Path) -> std::io::Result<()> {
    match tokio::fs::remove_dir_all(folder).await {
        Err(error) if error.kind() != std::io::ErrorKind::NotFound => Err(error),
        _ => Ok(()),
    }
}

/// uv, told to keep its cache and its Pythons beside the engines.
fn uv(engines: &Path, program: &Path) -> tokio::process::Command {
    let mut command = tokio::process::Command::new(program);
    command
        .env("UV_PYTHON_INSTALL_DIR", engines.join(".python"))
        .env("UV_PYTHON_PREFERENCE", "only-managed")
        .env("UV_CACHE_DIR", engines.join(".uv-cache"))
        .stdin(Stdio::null());
    command
}

/// The installer's command: `uv run` with a Python uv manages, kept beside the engines.
fn installer(manager: &EngineManager, worker: &str) -> tokio::process::Command {
    let places = &manager.places;
    let mut command = uv(&places.engines, &manager.uv);
    command
        .args(["run", "--no-project", "--python", "3.12", "python", "-m", "glaise_engines"])
        .args(["install", worker, "--engines"])
        .arg(&places.engines)
        .arg("--workers")
        .arg(&places.workers)
        .arg("--version")
        .arg(VERSION)
        .arg("--uv")
        .arg(&manager.uv)
        .env("PYTHONPATH", places.workers.join("engines").join("src"))
        .kill_on_drop(true);
    command
}

/// The worker is stopped and forgotten: its engine is about to change.
async fn stop_worker(app: &App, manager: &EngineManager, worker: &str) {
    manager.workers.stop(worker).await;
    app.registry.remove(worker);
    app.announce(Event::Workers { workers: app.registry.snapshot() });
}

async fn run_installation(app: Arc<App>, worker: String) {
    let Some(manager) = app.engines.get() else { return };
    stop_worker(&app, manager, &worker).await;
    let outcome = install_engine(&app, manager, &worker).await;
    manager.under_way().installing.remove(&worker);
    match outcome {
        Ok(true) => start_worker(&app, manager, &worker),
        Ok(false) => tracing::warn!(worker, "the engine could not be installed"),
        Err(error) => {
            tracing::error!(worker, %error, "the installer of the engine could not be run");
            manager.under_way().could_not_start.insert(worker.clone(), error);
        }
    }
    announce(&app, manager);
}

/// Runs the installer to its end, passing its steps on. True when the engine is complete.
async fn install_engine(app: &App, manager: &EngineManager, worker: &str) -> Result<bool, String> {
    let log = log_file(&app.config.data_dir, worker).map_err(|error| error.to_string())?;
    let mut command = installer(manager, worker);
    command.stdout(Stdio::piped()).stderr(log);
    let mut child = command.spawn().map_err(|error| {
        format!(
            "cannot run {} (install uv, or give its path with GLAISE_UV): {error}",
            manager.uv.display()
        )
    })?;
    let Some(stdout) = child.stdout.take() else {
        return Err("the installer gave no output".to_owned());
    };
    let mut lines = BufReader::new(stdout).lines();
    while let Ok(Some(line)) = lines.next_line().await {
        let Ok(told) = serde_json::from_str::<Told>(&line) else { continue };
        if let (Some(step), Some(steps), Some(label)) = (told.step, told.steps, told.label) {
            manager
                .under_way()
                .installing
                .insert(worker.to_owned(), Some(EngineProgress { step, steps, label }));
            announce(app, manager);
        }
    }
    let status = child.wait().await.map_err(|error| error.to_string())?;
    Ok(status.success() && manager.places.complete(worker))
}

fn start_worker(app: &App, manager: &EngineManager, worker: &str) {
    let started = local::free_local_ports(1)
        .map_err(anyhow::Error::from)
        .and_then(|ports| local::worker(worker, &manager.places, ports[0]));
    match started {
        Ok((address, process)) => {
            app.registry.add(&address);
            manager.workers.start(process);
            app.announce(Event::Workers { workers: app.registry.snapshot() });
            app.wake.notify_one();
        }
        Err(error) => tracing::error!(worker, %error, "the worker of the new engine cannot start"),
    }
}

/// Where the installer writes what uv prints: `logs/engine-<worker>.log`, added to.
fn log_file(data_dir: &Path, worker: &str) -> std::io::Result<std::fs::File> {
    let folder = data_dir.join(LOGS_DIR);
    std::fs::create_dir_all(&folder)?;
    std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(folder.join(format!("engine-{worker}.log")))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_engine_is_current_only_when_every_lock_it_copied_is_the_packages_own() {
        let root = tempfile::tempdir().expect("a folder");
        let copies = root.path().join("locks");
        let workers = root.path().join("workers");
        for (folder, text) in [("rig", "a"), ("rig/tool", "b")] {
            std::fs::create_dir_all(copies.join(folder)).unwrap();
            std::fs::create_dir_all(workers.join(folder)).unwrap();
            std::fs::write(copies.join(folder).join("uv.lock"), text).unwrap();
            std::fs::write(workers.join(folder).join("uv.lock"), text).unwrap();
        }
        assert!(locks_current(&copies, &workers));
        std::fs::write(workers.join("rig/tool/uv.lock"), "c").unwrap();
        assert!(!locks_current(&copies, &workers));
        // No copy at all: nothing says the engine is current.
        assert!(!locks_current(&root.path().join("nowhere"), &workers));
    }

    #[tokio::test]
    async fn deleting_the_last_engine_deletes_what_the_engines_shared() {
        let engines = tempfile::tempdir().expect("a folder");
        for folder in ["judge/venv", "image/venv", ".uv-cache", ".python", ".downloads"] {
            std::fs::create_dir_all(engines.path().join(folder)).unwrap();
        }
        // Another engine is left: the shared cache stays (uv prunes it, not run here).
        let no_uv = Path::new("/nonexistent/uv");
        delete_engine(engines.path(), no_uv, "judge").await.expect("deleted");
        assert!(!engines.path().join("judge").exists());
        assert!(engines.path().join(".uv-cache").exists());
        delete_engine(engines.path(), no_uv, "image").await.expect("deleted");
        for shared in SHARED {
            assert!(!engines.path().join(shared).exists(), "{shared} is left");
        }
        // Deleting what is already gone is not an error.
        delete_engine(engines.path(), no_uv, "image").await.expect("nothing to delete");
    }
}
