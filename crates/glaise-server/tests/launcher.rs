//! The launcher of worker processes, driven through the real `glaise` binary: `glaise serve
//! --launch demo` starts the simulated workers found beside it, restarts one that dies, stops
//! them all with itself, and leaves none behind when it is killed.
//!
//! Linux only: the tests read `/proc` to see which processes exist, and the last one checks a
//! promise only Linux keeps so far (see `launcher/lifeline.rs`).
//!
//! The simulated worker is another package of the workspace. `cargo test --workspace` builds
//! its binary beside `glaise`; `cargo test -p glaise-server` alone does not.
#![cfg(target_os = "linux")]

use std::future::Future;
use std::net::{SocketAddr, TcpListener};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitStatus, Stdio};
use std::time::{Duration, Instant};

use glaise_protocol::api::SystemInfo;
use rustix::process::{Pid, Signal, kill_process};
use tempfile::TempDir;

const GLAISE: &str = env!("CARGO_BIN_EXE_glaise");
const ROLES: [&str; 6] = ["image", "shape", "judge", "rig", "animation", "assembly"];

/// One `glaise serve --launch demo`, killed when the value is dropped so that a failed test
/// leaves nothing running.
struct Demo {
    glaise: Child,
    address: SocketAddr,
    data_dir: TempDir,
}

impl Demo {
    fn start() -> Self {
        let mock = Path::new(GLAISE).with_file_name("glaise-mock-worker");
        assert!(
            mock.is_file(),
            "{} is missing: build it with `cargo build -p glaise-mock-worker` \
             (`cargo test --workspace` does)",
            mock.display()
        );
        let data_dir = TempDir::new().expect("temporary data directory");
        let address = free_address();
        let log = std::fs::File::create(data_dir.path().join("glaise.log")).expect("a log file");
        let glaise = Command::new(GLAISE)
            .args(["serve", "--launch", "demo", "--poll-ms", "50"])
            .arg("--listen")
            .arg(address.to_string())
            .arg("--data-dir")
            .arg(data_dir.path())
            // Nothing of the machine that runs the tests may reach the control plane under test.
            .env_remove("GLAISE_WORKERS")
            .env_remove("GLAISE_LAUNCH")
            .env_remove("GLAISE_ACCESS_TOKEN")
            .env_remove("GLAISE_UI_DIR")
            .stdin(Stdio::null())
            .stdout(log.try_clone().expect("a second handle on the log"))
            .stderr(log)
            .spawn()
            .expect("start glaise");
        Self { glaise, address, data_dir }
    }

    fn pid(&self) -> u32 {
        self.glaise.id()
    }

    /// What the control plane printed so far, for the message of a failed test.
    fn log(&self) -> String {
        std::fs::read_to_string(self.data_dir.path().join("glaise.log")).unwrap_or_default()
    }

    fn worker_log(&self, role: &str) -> PathBuf {
        self.data_dir.path().join("logs").join(format!("{role}.log"))
    }

    /// How many of its workers the control plane reaches right now.
    async fn workers_reached(&self) -> usize {
        let url = format!("http://{}/api/v1/system", self.address);
        let Ok(response) = reqwest::get(url).await else { return 0 };
        let Ok(system) = response.json::<SystemInfo>().await else { return 0 };
        system.workers.iter().filter(|worker| worker.reachable).count()
    }

    /// Waits until the six workers answer, and gives their process identifiers.
    async fn six_workers(&self) -> Vec<u32> {
        self.wait("the six workers to be reached", async || {
            self.workers_reached().await == ROLES.len()
                && children_of(self.pid()).len() == ROLES.len()
        })
        .await;
        children_of(self.pid())
    }

    /// Waits, for up to twenty seconds, until the control plane has ended, and gives its status.
    async fn ended(&mut self) -> ExitStatus {
        let deadline = Instant::now() + Duration::from_secs(20);
        loop {
            if let Some(status) = self.glaise.try_wait().expect("the state of glaise") {
                return status;
            }
            assert!(Instant::now() < deadline, "glaise did not end\n{}", self.log());
            tokio::time::sleep(Duration::from_millis(50)).await;
        }
    }

    /// Polls `reached` for up to twenty seconds; fails with the log of the control plane.
    async fn wait<F: Future<Output = bool>>(&self, what: &str, reached: impl Fn() -> F) {
        let deadline = Instant::now() + Duration::from_secs(20);
        while !reached().await {
            assert!(Instant::now() < deadline, "timed out waiting for {what}\n{}", self.log());
            tokio::time::sleep(Duration::from_millis(50)).await;
        }
    }
}

impl Drop for Demo {
    fn drop(&mut self) {
        let _ = self.glaise.kill();
        let _ = self.glaise.wait();
    }
}

/// A local address nobody listens on.
fn free_address() -> SocketAddr {
    let listener = TcpListener::bind("127.0.0.1:0").expect("a free port");
    listener.local_addr().expect("its address")
}

fn send(signal: Signal, pid: u32) {
    let pid = Pid::from_raw(i32::try_from(pid).expect("a process identifier")).expect("not zero");
    kill_process(pid, signal).expect("send the signal");
}

/// The state letter and the parent of a process, read from `/proc/<pid>/stat`. Absent when the
/// process does not exist.
fn state_and_parent(pid: u32) -> Option<(char, u32)> {
    let stat = std::fs::read_to_string(format!("/proc/{pid}/stat")).ok()?;
    // The second field is the command name in brackets and may itself hold spaces or brackets:
    // the fixed fields start after the last closing one.
    let mut fields = stat.rsplit_once(')')?.1.split_whitespace();
    let state = fields.next()?.chars().next()?;
    Some((state, fields.next()?.parse().ok()?))
}

/// Whether a process still runs. One that ended and waits to be collected (a zombie) does not:
/// in a container without an init process, nobody collects the orphans.
fn runs(pid: u32) -> bool {
    state_and_parent(pid).is_some_and(|(state, _)| state != 'Z')
}

/// The running processes whose parent is `parent`.
fn children_of(parent: u32) -> Vec<u32> {
    let entries = std::fs::read_dir("/proc").expect("read /proc");
    entries
        .filter_map(|entry| entry.ok()?.file_name().to_str()?.parse::<u32>().ok())
        .filter(|pid| {
            state_and_parent(*pid).is_some_and(|(state, ppid)| ppid == parent && state != 'Z')
        })
        .collect()
}

/// The command line of a process, its arguments separated by spaces.
fn command_line(pid: u32) -> String {
    let raw = std::fs::read(format!("/proc/{pid}/cmdline")).unwrap_or_default();
    String::from_utf8_lossy(&raw).replace('\0', " ")
}

#[tokio::test]
async fn the_demo_launch_starts_its_workers_restarts_one_that_dies_and_stops_them_all() {
    let mut demo = Demo::start();
    let workers = demo.six_workers().await;

    // Each child is the simulated worker itself: the relay that started it became it.
    for role in ROLES {
        let wanted = format!("--profile {role} ");
        let found = workers.iter().filter(|pid| {
            let line = command_line(**pid);
            line.contains("glaise-mock-worker serve") && line.contains(&wanted)
        });
        assert_eq!(found.count(), 1, "one process for the {role} worker");
        let log = std::fs::read_to_string(demo.worker_log(role)).expect("the log of the worker");
        assert!(log.contains("mock worker started"), "{role}.log: {log}");
    }

    // A worker that dies is started again, on the same address.
    let victim = workers[0];
    send(Signal::KILL, victim);
    demo.wait("the killed worker to be replaced", async || {
        let now = children_of(demo.pid());
        now.len() == ROLES.len()
            && !now.contains(&victim)
            && demo.workers_reached().await == ROLES.len()
    })
    .await;
    let log = demo.log();
    assert!(log.contains("worker ended by itself"), "{log}");

    // Asked to stop, the control plane stops its workers first and ends well.
    let workers = children_of(demo.pid());
    send(Signal::TERM, demo.pid());
    let status = demo.ended().await;
    assert!(status.success(), "glaise ended with {status}\n{}", demo.log());
    // Stopped by their parent, they were collected by it too: not even a zombie is left.
    let left: Vec<u32> =
        workers.into_iter().filter(|pid| state_and_parent(*pid).is_some()).collect();
    assert!(left.is_empty(), "workers left after a clean stop: {left:?}\n{}", demo.log());
}

#[tokio::test]
async fn workers_do_not_outlive_a_control_plane_that_is_killed() {
    let mut demo = Demo::start();
    let workers = demo.six_workers().await;

    // SIGKILL: the control plane gets no chance to stop anything itself.
    demo.glaise.kill().expect("kill glaise");
    demo.ended().await;
    demo.wait("the workers to end with the control plane", async || {
        !workers.iter().any(|pid| runs(*pid))
    })
    .await;
}

#[test]
fn the_demo_launch_refuses_workers_given_by_address() {
    let data_dir = TempDir::new().expect("temporary data directory");
    let output = Command::new(GLAISE)
        .args(["serve", "--launch", "demo", "--worker", "image=http://127.0.0.1:9"])
        .arg("--data-dir")
        .arg(data_dir.path())
        .arg("--listen")
        .arg(free_address().to_string())
        .env_remove("GLAISE_ACCESS_TOKEN")
        .output()
        .expect("run glaise");
    assert!(!output.status.success());
    let said = String::from_utf8_lossy(&output.stderr);
    assert!(said.contains("--launch demo starts its own workers"), "{said}");
    // Refused before anything was started or written.
    assert!(!data_dir.path().join("logs").exists());
}
