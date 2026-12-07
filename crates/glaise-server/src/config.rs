//! Options of `glaise serve`. Each one can also be set through an environment variable, which is
//! how the container images are configured.

use std::net::SocketAddr;
use std::path::PathBuf;
use std::time::Duration;

use glaise_core::memory::Budget;
use glaise_protocol::common::Secret;

#[derive(Debug, Clone, clap::Args)]
pub struct ServeConfig {
    /// Address the HTTP server listens on.
    #[arg(long, env = "GLAISE_LISTEN", default_value = "127.0.0.1:8080")]
    pub listen: SocketAddr,

    /// Directory shared with the workers: the database and every generated file live there.
    #[arg(long, env = "GLAISE_DATA_DIR", default_value = "data")]
    pub data_dir: PathBuf,

    /// A worker, written `name=url`. Repeat the option, or separate entries with commas.
    #[arg(long = "worker", env = "GLAISE_WORKERS", value_delimiter = ',', value_parser = parse_worker)]
    pub workers: Vec<WorkerAddress>,

    /// Directory of the built interface. Without it only the API is served.
    #[arg(long, env = "GLAISE_UI_DIR")]
    pub ui_dir: Option<PathBuf>,

    /// VRAM the application may use, in mebibytes. Set together with the RAM budget.
    #[arg(long, env = "GLAISE_VRAM_BUDGET_MB", requires = "ram_budget_mb")]
    pub vram_budget_mb: Option<u32>,

    /// RAM the application may use, in mebibytes.
    #[arg(long, env = "GLAISE_RAM_BUDGET_MB", requires = "vram_budget_mb")]
    pub ram_budget_mb: Option<u32>,

    /// A library of the prototype to import from: its `items` folder, or a folder around it.
    /// It is only read.
    #[arg(long, env = "GLAISE_PROTOTYPE_LIBRARY")]
    pub prototype_library: Option<PathBuf>,

    /// How often workers are asked for their status, in milliseconds.
    #[arg(long, env = "GLAISE_POLL_MS", default_value_t = 500)]
    pub poll_ms: u64,

    /// How long a worker is waited for, in seconds, before its jobs fail: a running job when the
    /// worker is silent, a waiting job when it is silent or keeps refusing its settings (budget
    /// and token) while idle.
    #[arg(long, env = "GLAISE_WORKER_GRACE_S", default_value_t = 30)]
    pub worker_grace_s: u64,

    /// The token that opens the application to another machine, sixteen characters at least.
    /// Without it nothing is asked. Prefer the environment variable: an option shows in the list
    /// of processes.
    #[arg(long, env = "GLAISE_ACCESS_TOKEN", hide_env_values = true)]
    pub access_token: Option<String>,

    /// The Hugging Face token of the environment. The workers read the same variable themselves;
    /// the control plane only needs it to tell the interface that a token is set.
    #[arg(long, env = "HF_TOKEN", hide_env_values = true, hide = true)]
    pub hugging_face_token: Option<Secret>,

    /// The address of this machine the application is published on (in a container, the
    /// address of the host, not `GLAISE_LISTEN`); the address of `GLAISE_LISTEN` when absent.
    /// Glaise refuses to start when other machines can reach it and no access token is set.
    #[arg(long, env = "GLAISE_PUBLISHED_ADDRESS")]
    pub published_address: Option<String>,

    /// Host names, beside `localhost` and the loopback addresses, under which the API answers
    /// while no access token is set (comma-separated): the name of the service in a Compose
    /// network, or a local name of this machine. Any other name is refused, so that a page of
    /// another site cannot reach the API through DNS rebinding.
    #[arg(long, env = "GLAISE_ALLOWED_HOSTS", value_delimiter = ',')]
    pub allowed_hosts: Vec<String>,
}

impl ServeConfig {
    /// The memory budget given through configuration, if any.
    pub fn budget(&self) -> Option<Budget> {
        Some(Budget { vram_mb: self.vram_budget_mb?, ram_mb: self.ram_budget_mb? })
    }

    pub fn poll_interval(&self) -> Duration {
        Duration::from_millis(self.poll_ms)
    }

    pub fn worker_grace(&self) -> Duration {
        Duration::from_secs(self.worker_grace_s)
    }

    pub fn database_path(&self) -> PathBuf {
        self.data_dir.join("glaise.db")
    }

    /// Where workers write the files of each job. The only part of the data directory served over HTTP.
    pub fn jobs_dir(&self) -> PathBuf {
        self.data_dir.join(JOBS_DIR)
    }
}

/// Name of the directory of job files inside the data directory.
pub use glaise_core::lineage::JOBS_DIR;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WorkerAddress {
    pub name: String,
    pub url: String,
}

fn parse_worker(text: &str) -> Result<WorkerAddress, String> {
    let (name, url) = text.split_once('=').ok_or_else(|| {
        format!("expected name=url, for example image=http://image:8000, got {text:?}")
    })?;
    if name.is_empty() || !(url.starts_with("http://") || url.starts_with("https://")) {
        return Err(format!("expected name=url with an http(s) URL, got {text:?}"));
    }
    Ok(WorkerAddress { name: name.to_string(), url: url.trim_end_matches('/').to_string() })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_worker_is_written_name_equals_url() {
        let worker = parse_worker("image=http://image:8000/").unwrap();
        assert_eq!(worker, WorkerAddress { name: "image".into(), url: "http://image:8000".into() });
        assert!(parse_worker("http://image:8000").is_err());
        assert!(parse_worker("image=image:8000").is_err());
        assert!(parse_worker("=http://image:8000").is_err());
    }

    #[test]
    fn allowed_hosts_are_separated_by_commas_and_may_end_with_one() {
        #[derive(clap::Parser)]
        struct Command {
            #[command(flatten)]
            serve: ServeConfig,
        }
        // `compose.yaml` writes `glaise,${GLAISE_ALLOWED_HOSTS:-}`: an empty last entry.
        let parsed =
            <Command as clap::Parser>::try_parse_from(["glaise", "--allowed-hosts=glaise,"])
                .expect("the options are valid");
        assert_eq!(parsed.serve.allowed_hosts, ["glaise", ""]);
        let none = <Command as clap::Parser>::try_parse_from(["glaise"]).expect("no option");
        assert!(none.serve.allowed_hosts.is_empty());
    }
}
