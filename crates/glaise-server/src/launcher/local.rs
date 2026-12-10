//! The local profile: the real workers, each run from its engine on this machine, without
//! Docker (ADR 0063).
//!
//! An engine is a folder under the engines folder, installed by `glaise_engines` (the Python
//! installer shipped with the workers' code). What the control plane needs of it is two files:
//!
//! - `installed.json`, written last by the installer: the engine is complete;
//! - `launch.json`: the program that runs the worker, its arguments and its environment, with
//!   three placeholders this module replaces: `{engine}`, `{workers}` and `{models}`.
//!
//! The control plane knows nothing else of an engine: which packages, which files, which
//! variables a worker needs is the installer's business, beside the code of the workers.
//!
//! A worker whose engine is not installed is not started, and the control plane is not told of
//! it: the interface shows only the workers that run.

use std::collections::BTreeMap;
use std::ffi::OsString;
use std::path::{Path, PathBuf};

use anyhow::{Context, bail};
use serde::Deserialize;

pub use super::demo::{ROLES, free_local_ports};
use super::{Plan, WorkerProcess};
use crate::config::WorkerAddress;

/// The mark of a complete engine, written last by the installer.
pub const INSTALLED: &str = "installed.json";
/// How the worker of an engine is started.
pub const LAUNCH: &str = "launch.json";

/// Where the local profile finds what it starts.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Places {
    /// The data directory shared with the workers.
    pub data: PathBuf,
    /// The folder of the engines, one folder per worker.
    pub engines: PathBuf,
    /// The code of the workers, shipped with the application (`sdk/src`, `judge/src`...).
    pub workers: PathBuf,
    /// The model files.
    pub models: PathBuf,
}

/// `launch.json`, as the installer writes it.
#[derive(Debug, Clone, Deserialize, PartialEq, Eq)]
struct LaunchFile {
    program: String,
    args: Vec<String>,
    #[serde(default)]
    env: BTreeMap<String, String>,
    /// PYTHONPATH, in order: it replaces any the control plane was started with.
    #[serde(default)]
    python_path: Vec<String>,
    /// Put before the PATH of the control plane.
    #[serde(default)]
    path: Vec<String>,
    /// Put before LD_LIBRARY_PATH.
    #[serde(default)]
    library_path: Vec<String>,
}

pub fn plan(places: &Places) -> anyhow::Result<Plan> {
    let places = places.absolute()?;
    if !places.workers.join("sdk").is_dir() {
        bail!(
            "--launch local needs the code of the workers, and {} does not hold it: \
             give its folder with --workers-dir (GLAISE_WORKERS_DIR)",
            places.workers.display()
        );
    }
    let installed: Vec<&str> = ROLES
        .into_iter()
        .filter(|role| {
            let complete = places.complete(role);
            if !complete {
                tracing::info!(worker = role, "no engine installed: the worker is not started");
            }
            complete
        })
        .collect();
    let ports = free_local_ports(installed.len()).context("cannot find free local ports")?;
    let mut plan = Plan { addresses: Vec::new(), processes: Vec::new() };
    for (role, port) in installed.into_iter().zip(ports) {
        let (address, process) = worker(role, &places, port)?;
        plan.addresses.push(address);
        plan.processes.push(process);
    }
    Ok(plan)
}

/// Where the worker of an installed engine listens, and its process, on `port` of this machine.
pub fn worker(
    role: &str,
    places: &Places,
    port: u16,
) -> anyhow::Result<(WorkerAddress, WorkerProcess)> {
    let file = places.engines.join(role).join(LAUNCH);
    let text = std::fs::read_to_string(&file)
        .with_context(|| format!("cannot read {}", file.display()))?;
    let launch: LaunchFile = serde_json::from_str(&text)
        .with_context(|| format!("{} is not a launch file", file.display()))?;
    let listen = format!("127.0.0.1:{port}");
    let address = WorkerAddress { name: role.to_owned(), url: format!("http://{listen}") };
    Ok((address, process(role, &launch, places, &listen, &current_env())))
}

impl Places {
    /// The same places as absolute paths: a worker reads them from another folder.
    pub fn absolute(&self) -> anyhow::Result<Self> {
        Ok(Self {
            data: absolute(&self.data)?,
            engines: absolute(&self.engines)?,
            workers: absolute(&self.workers)?,
            models: absolute(&self.models)?,
        })
    }

    /// Whether the engine of `role` is complete: the installer wrote its last file.
    pub fn complete(&self, role: &str) -> bool {
        self.engines.join(role).join(INSTALLED).is_file()
    }
}

/// The variables of the control plane a worker's own are put in front of.
struct Inherited {
    path: Option<OsString>,
    library_path: Option<OsString>,
}

fn current_env() -> Inherited {
    Inherited { path: std::env::var_os("PATH"), library_path: std::env::var_os("LD_LIBRARY_PATH") }
}

/// The process of one worker. Pure: the tests give it every input.
fn process(
    role: &str,
    launch: &LaunchFile,
    places: &Places,
    listen: &str,
    inherited: &Inherited,
) -> WorkerProcess {
    let engine = places.engines.join(role);
    let fill = |text: &str| fill(text, &engine, places);
    let mut env: Vec<(OsString, OsString)> =
        launch.env.iter().map(|(name, value)| (name.into(), fill(value).into())).collect();
    env.push(("GLAISE_WORKER_LISTEN".into(), listen.into()));
    env.push(("GLAISE_DATA_DIR".into(), places.data.clone().into()));
    if !launch.python_path.is_empty() {
        env.push(("PYTHONPATH".into(), joined(launch.python_path.iter().map(|p| fill(p)), None)));
    }
    if !launch.path.is_empty() {
        let path = joined(launch.path.iter().map(|p| fill(p)), inherited.path.as_ref());
        env.push(("PATH".into(), path));
    }
    if !launch.library_path.is_empty() {
        let library_path =
            joined(launch.library_path.iter().map(|p| fill(p)), inherited.library_path.as_ref());
        env.push(("LD_LIBRARY_PATH".into(), library_path));
    }
    WorkerProcess {
        name: role.to_owned(),
        program: PathBuf::from(fill(&launch.program)),
        args: launch.args.iter().map(|arg| fill(arg).into()).collect(),
        env,
    }
}

fn fill(text: &str, engine: &Path, places: &Places) -> String {
    text.replace("{engine}", &engine.to_string_lossy())
        .replace("{workers}", &places.workers.to_string_lossy())
        .replace("{models}", &places.models.to_string_lossy())
}

/// Entries joined by `:`, then the inherited value if there is one (an empty one is left out:
/// an empty entry would mean the current folder).
fn joined(entries: impl Iterator<Item = String>, inherited: Option<&OsString>) -> OsString {
    let mut all: Vec<OsString> = entries.map(OsString::from).collect();
    if let Some(inherited) = inherited.filter(|value| !value.is_empty()) {
        all.push(inherited.clone());
    }
    all.join(std::ffi::OsStr::new(":"))
}

fn absolute(path: &Path) -> anyhow::Result<PathBuf> {
    std::path::absolute(path).with_context(|| format!("cannot resolve {}", path.display()))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn places() -> Places {
        Places {
            data: "/home/u/.local/share/glaise3d".into(),
            engines: "/home/u/.local/share/glaise3d/engines".into(),
            workers: "/tmp/.mount_x/usr/share/glaise3d/workers".into(),
            models: "/home/u/.local/share/glaise3d/models".into(),
        }
    }

    fn launch() -> LaunchFile {
        serde_json::from_str(
            r#"{
                "program": "{engine}/venv/bin/python",
                "args": ["-m", "glaise_judge"],
                "env": {"HF_HOME": "{models}/huggingface", "PYTHONUNBUFFERED": "1"},
                "python_path": ["{workers}/sdk/src", "{workers}/judge/src"],
                "path": ["{engine}/llama"],
                "library_path": ["{engine}/llama"]
            }"#,
        )
        .expect("a launch file")
    }

    fn value<'a>(worker: &'a WorkerProcess, name: &str) -> Option<&'a str> {
        worker.env.iter().find(|(key, _)| key == name).and_then(|(_, value)| value.to_str())
    }

    #[test]
    fn the_placeholders_become_the_places_of_this_start() {
        let inherited = Inherited { path: Some("/usr/bin:/bin".into()), library_path: None };
        let worker = process("judge", &launch(), &places(), "127.0.0.1:4003", &inherited);

        // Joined as the system joins paths: the same test passes on Windows.
        let engine = places().engines.join("judge");
        let engine = engine.display();
        assert_eq!(worker.name, "judge");
        assert_eq!(worker.program, PathBuf::from(format!("{engine}/venv/bin/python")));
        assert_eq!(worker.args, ["-m", "glaise_judge"]);
        assert_eq!(
            value(&worker, "HF_HOME"),
            Some("/home/u/.local/share/glaise3d/models/huggingface")
        );
        assert_eq!(value(&worker, "GLAISE_WORKER_LISTEN"), Some("127.0.0.1:4003"));
        assert_eq!(value(&worker, "GLAISE_DATA_DIR"), Some("/home/u/.local/share/glaise3d"));
        assert_eq!(
            value(&worker, "PYTHONPATH"),
            Some(
                "/tmp/.mount_x/usr/share/glaise3d/workers/sdk/src:\
                 /tmp/.mount_x/usr/share/glaise3d/workers/judge/src"
            )
        );
        assert_eq!(value(&worker, "PATH"), Some(format!("{engine}/llama:/usr/bin:/bin").as_str()));
        // Nothing inherited: no empty entry, which would mean the current folder.
        assert_eq!(value(&worker, "LD_LIBRARY_PATH"), Some(format!("{engine}/llama").as_str()));
    }

    #[test]
    fn only_the_workers_with_an_installed_engine_are_started() {
        let root = tempfile::tempdir().expect("a folder");
        let places = Places {
            data: root.path().join("data"),
            engines: root.path().join("engines"),
            workers: root.path().join("workers"),
            models: root.path().join("models"),
        };
        std::fs::create_dir_all(places.workers.join("sdk")).unwrap();
        // judge: complete; shape: launch file but never finished; the others: nothing.
        for (role, done) in [("judge", true), ("shape", false)] {
            let engine = places.engines.join(role);
            std::fs::create_dir_all(&engine).unwrap();
            std::fs::write(engine.join(LAUNCH), r#"{"program": "{engine}/p", "args": []}"#)
                .unwrap();
            if done {
                std::fs::write(engine.join(INSTALLED), "{}").unwrap();
            }
        }

        let plan = plan(&places).expect("a plan");
        let names: Vec<&str> = plan.addresses.iter().map(|a| a.name.as_str()).collect();
        assert_eq!(names, ["judge"]);
        assert_eq!(plan.processes[0].program, places.engines.join("judge/p"));
    }

    #[test]
    fn without_the_code_of_the_workers_nothing_starts() {
        let root = tempfile::tempdir().expect("a folder");
        let places = Places {
            data: root.path().into(),
            engines: root.path().into(),
            workers: root.path().join("nowhere"),
            models: root.path().into(),
        };
        let error = plan(&places).expect_err("no workers folder").to_string();
        assert!(error.contains("--workers-dir"), "{error}");
    }
}
