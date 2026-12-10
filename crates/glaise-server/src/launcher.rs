//! Who starts the workers.
//!
//! The control plane reaches a worker by its URL and nothing else, so it does not care how the
//! worker came to run. Somebody has to start it, though, and there are two answers, both behind
//! [`plan`] and [`Launcher`]:
//!
//! - **external**, the default: somebody else starts the workers (Docker Compose does) and
//!   `--worker name=url` says where each one is. Nothing is started here.
//! - **demo**: the control plane starts the six simulated workers itself, as processes of this
//!   machine, each on a local port of its own. One command is then the whole application.
//! - **local**: the control plane starts the real workers itself, each from its engine
//!   installed on this machine, without Docker (ADR 0063).
//!
//! A worker started here is watched for as long as the control plane runs:
//!
//! - [`supervisor`]: starts it again when it stops (the rule is `glaise_core::restart`) and
//!   stops it with the control plane;
//! - [`lifeline`]: makes sure it does not outlive a control plane that was killed;
//! - [`logs`]: keeps what it prints in `<data directory>/logs/<worker>.log`.
//!
//! [`demo`] and [`local`] are the two profiles.

mod demo;
mod lifeline;
pub mod local;
mod logs;
mod supervisor;

use std::ffi::OsString;
use std::path::{Path, PathBuf};

use anyhow::{Context, bail};
use glaise_core::restart::Policy;
use tokio::sync::{oneshot, watch};

use crate::config::{ServeConfig, WorkerAddress};

pub use lifeline::{RELAY_COMMAND, run_worker};

/// Name of the directory of worker logs inside the data directory.
pub const LOGS_DIR: &str = "logs";

/// The answers to "who starts the workers".
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, clap::ValueEnum)]
pub enum Launch {
    /// Somebody else starts the workers; `--worker` says where they are.
    #[default]
    External,
    /// The control plane starts the simulated workers found beside its own executable.
    Demo,
    /// The control plane starts the real workers whose engines are installed on this machine.
    Local,
}

/// The launcher option of `glaise serve`.
#[derive(Debug, Clone, clap::Args)]
pub struct LaunchConfig {
    /// Who starts the workers: `external` expects them at the addresses given with `--worker`;
    /// `demo` starts the six simulated workers as processes of this machine, restarts one that
    /// stops and stops them all on exit; `local` does the same with the real workers whose
    /// engines are installed.
    #[arg(long, env = "GLAISE_LAUNCH", value_enum, default_value_t)]
    pub launch: Launch,

    /// With `--launch local`: the folder of the engines. `engines` in the data directory when
    /// absent.
    #[arg(long, env = "GLAISE_ENGINES_DIR", value_name = "DIR")]
    pub engines_dir: Option<PathBuf>,

    /// With `--launch local`: the code of the workers. `../share/glaise3d/workers` from the
    /// executable when absent, where the packages put it.
    #[arg(long, env = "GLAISE_WORKERS_DIR", value_name = "DIR")]
    pub workers_dir: Option<PathBuf>,

    /// With `--launch local`: the folder of the model files. `models` in the data directory
    /// when absent.
    #[arg(long, env = "GLAISE_MODELS_DIR", value_name = "DIR")]
    pub models_dir: Option<PathBuf>,
}

impl LaunchConfig {
    /// Where the local profile finds engines, code and models.
    pub fn places(&self, data_dir: &Path) -> anyhow::Result<local::Places> {
        let workers = match &self.workers_dir {
            Some(folder) => folder.clone(),
            None => {
                let own = std::env::current_exe()
                    .context("cannot tell where glaise itself is installed")?;
                let bin = own.parent().unwrap_or(Path::new("."));
                bin.join("..").join("share").join("glaise3d").join("workers")
            }
        };
        Ok(local::Places {
            data: data_dir.to_path_buf(),
            engines: self.engines_dir.clone().unwrap_or_else(|| data_dir.join("engines")),
            workers,
            models: self.models_dir.clone().unwrap_or_else(|| data_dir.join("models")),
        })
    }
}

/// A worker to run as a process of this machine.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WorkerProcess {
    /// The name the control plane knows the worker by; also the name of its log.
    pub name: String,
    pub program: PathBuf,
    pub args: Vec<OsString>,
    /// Variables set for the worker, on top of those of the control plane.
    pub env: Vec<(OsString, OsString)>,
}

/// What a launch comes to: where the control plane will find its workers, and which of them it
/// has to run itself.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Plan {
    pub addresses: Vec<WorkerAddress>,
    pub processes: Vec<WorkerProcess>,
}

/// Works out the plan of a launch. Nothing is started yet: [`Launcher::start`] does that, once
/// the rest of the control plane is ready.
pub fn plan(launch: &LaunchConfig, config: &ServeConfig) -> anyhow::Result<Plan> {
    if launch.launch != Launch::External && !config.workers.is_empty() {
        bail!(
            "--launch {} starts its own workers: remove --worker (GLAISE_WORKERS), \
             or use --launch external to reach workers started elsewhere",
            if launch.launch == Launch::Demo { "demo" } else { "local" }
        );
    }
    match launch.launch {
        Launch::External => Ok(Plan { addresses: config.workers.clone(), processes: Vec::new() }),
        Launch::Demo => demo::plan(&config.data_dir),
        Launch::Local => local::plan(&launch.places(&config.data_dir)?),
    }
}

/// The worker processes of this control plane, from their start to their end.
pub struct Launcher {
    stop: watch::Sender<bool>,
    /// Completes when every worker has stopped. Absent when there was nothing to start.
    stopped: Option<oneshot::Receiver<()>>,
}

impl Launcher {
    /// Starts every process of a plan and watches it until [`Launcher::stop`]. Their logs go to
    /// `logs_dir`. With no process (the external launch) this does nothing.
    pub fn start(processes: Vec<WorkerProcess>, logs_dir: &Path) -> anyhow::Result<Self> {
        let (stop, stopping) = watch::channel(false);
        if processes.is_empty() {
            return Ok(Self { stop, stopped: None });
        }
        std::fs::create_dir_all(logs_dir)
            .with_context(|| format!("cannot create the log directory {}", logs_dir.display()))?;
        let lifeline = lifeline::Lifeline::new().context("cannot prepare the worker processes")?;
        let logs_dir = logs_dir.to_path_buf();
        let runtime = tokio::runtime::Builder::new_current_thread().enable_all().build()?;
        let (done, stopped) = oneshot::channel();
        // One thread starts every worker and lives until the last one has stopped. It must not
        // be a thread that may end earlier: Linux ties a child to the thread that started it,
        // not to the process (see `lifeline`).
        std::thread::Builder::new().name("glaise-launcher".into()).spawn(move || {
            runtime.block_on(futures_util::future::join_all(processes.iter().map(|worker| {
                let policy = Policy::default();
                supervisor::watch(worker, &lifeline, &logs_dir, policy, stopping.clone())
            })));
            // Before anyone is told that the workers are stopped: on Windows this closes the
            // job, which ends what a worker may have left running.
            drop(lifeline);
            let _ = done.send(());
        })?;
        Ok(Self { stop, stopped: Some(stopped) })
    }

    /// Stops every worker and returns once none is left: each is asked to stop, then killed if
    /// it has not within a few seconds.
    pub async fn stop(self) {
        let _ = self.stop.send(true);
        if let Some(stopped) = self.stopped {
            let _ = stopped.await;
        }
    }
}
