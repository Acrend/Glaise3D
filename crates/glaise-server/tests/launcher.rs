//! The launcher of worker processes, driven through the real `glaise` binary: `glaise serve
//! --launch demo` starts the simulated workers found beside it, restarts one that dies, stops
//! them all with itself, and leaves none behind when it is killed.
//!
//! On Linux and on Windows, the two systems where a worker is tied to the control plane (see
//! `launcher/lifeline.rs`). The tests need to see which processes exist: [`processes`] reads
//! `/proc` on Linux and asks `sysinfo` on Windows.
//!
//! The simulated worker is another package of the workspace. `cargo test --workspace` builds
//! its binary beside `glaise`; `cargo test -p glaise-server` alone does not.
#![cfg(any(target_os = "linux", windows))]

use std::env::consts::EXE_SUFFIX;
use std::future::Future;
use std::net::{SocketAddr, TcpListener};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitStatus, Stdio};
use std::time::{Duration, Instant};

use glaise_protocol::api::SystemInfo;
use glaise_server::ready::Ready;
use tempfile::TempDir;

const GLAISE: &str = env!("CARGO_BIN_EXE_glaise");
const MOCK_WORKER: &str = "glaise-mock-worker";
const READY_FILE: &str = "ready.json";
const ROLES: [&str; 6] = ["image", "shape", "judge", "rig", "animation", "assembly"];

/// One `glaise serve --launch demo`, killed when the value is dropped so that a failed test
/// leaves nothing running.
struct Demo {
    glaise: Child,
    /// What the control plane wrote in its ready file: where it listens, which process it is.
    ready: Ready,
    data_dir: TempDir,
}

impl Demo {
    fn start() -> Self {
        Self::start_with(&[], Stdio::null())
    }

    /// A demo started with more options of `glaise serve`, and with that standard input.
    fn start_with(options: &[&str], stdin: Stdio) -> Self {
        let mock = Path::new(GLAISE).with_file_name(format!("{MOCK_WORKER}{EXE_SUFFIX}"));
        assert!(
            mock.is_file(),
            "{} is missing: build it with `cargo build -p glaise-mock-worker` \
             (`cargo test --workspace` does)",
            mock.display()
        );
        let data_dir = TempDir::new().expect("temporary data directory");
        let ready_file = data_dir.path().join(READY_FILE);
        let log = std::fs::File::create(data_dir.path().join("glaise.log")).expect("a log file");
        let mut glaise = Command::new(GLAISE)
            .args(["serve", "--launch", "demo", "--poll-ms", "50"])
            .args(options)
            // Any free port: the control plane says in its ready file which one it got.
            .args(["--listen", "127.0.0.1:0"])
            .arg("--ready-file")
            .arg(&ready_file)
            .arg("--data-dir")
            .arg(data_dir.path())
            // Nothing of the machine that runs the tests may reach the control plane under test.
            .env_remove("GLAISE_WORKERS")
            .env_remove("GLAISE_LAUNCH")
            .env_remove("GLAISE_ACCESS_TOKEN")
            .env_remove("GLAISE_UI_DIR")
            .env_remove("GLAISE_STOP_WHEN_STDIN_CLOSES")
            .env_remove("GLAISE_READY_FILE")
            .stdin(stdin)
            .stdout(log.try_clone().expect("a second handle on the log"))
            .stderr(log)
            .spawn()
            .expect("start glaise");
        let ready = match said_ready(&mut glaise, &ready_file) {
            Ok(ready) => ready,
            Err(why) => {
                // No `Demo` exists yet to end it when the test fails.
                let _ = glaise.kill();
                let _ = glaise.wait();
                let log = std::fs::read_to_string(data_dir.path().join("glaise.log"));
                panic!("{why}\n{}", log.unwrap_or_default());
            }
        };
        Self { glaise, ready, data_dir }
    }

    fn ready_file(&self) -> PathBuf {
        self.data_dir.path().join(READY_FILE)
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
        let url = format!("http://{}/api/v1/system", self.ready.listen);
        let Ok(response) = client().get(url).send().await else { return 0 };
        let Ok(system) = response.json::<SystemInfo>().await else { return 0 };
        system.workers.iter().filter(|worker| worker.reachable).count()
    }

    /// The worker processes of the control plane that run right now.
    fn workers(&self) -> Vec<u32> {
        let mut workers = processes::children_of(self.pid());
        workers.retain(|pid| processes::command_line(*pid).contains(MOCK_WORKER));
        // The same order from one call to the next, for who compares two of them.
        workers.sort_unstable();
        workers
    }

    /// Waits until the six workers answer, and gives their process identifiers.
    async fn six_workers(&self) -> Vec<u32> {
        self.wait("the six workers to be reached", async || {
            self.workers_reached().await == ROLES.len() && self.workers().len() == ROLES.len()
        })
        .await;
        self.workers()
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

/// A client that does not wait for ever on a control plane that listens and never answers.
fn client() -> reqwest::Client {
    reqwest::Client::builder().timeout(Duration::from_secs(5)).build().expect("an HTTP client")
}

/// Waits, for up to twenty seconds, for the file in which `glaise` says where it listens.
fn said_ready(glaise: &mut Child, file: &Path) -> Result<Ready, String> {
    let deadline = Instant::now() + Duration::from_secs(20);
    loop {
        // The file appears whole: one that can be read can be understood.
        if let Ok(text) = std::fs::read_to_string(file) {
            return serde_json::from_str(&text).map_err(|error| format!("{error} in {text:?}"));
        }
        if let Some(status) = glaise.try_wait().map_err(|error| error.to_string())? {
            return Err(format!("glaise ended with {status} before it listened"));
        }
        if Instant::now() >= deadline {
            return Err("glaise never said where it listens".to_owned());
        }
        std::thread::sleep(Duration::from_millis(20));
    }
}

/// A local address nobody listens on.
fn free_address() -> SocketAddr {
    let listener = TcpListener::bind("127.0.0.1:0").expect("a free port");
    listener.local_addr().expect("its address")
}

/// The processes of this machine, as far as these tests need them.
#[cfg(target_os = "linux")]
mod processes {
    use rustix::process::{Pid, Signal, kill_process};

    /// The state letter and the parent of a process, read from `/proc/<pid>/stat`. Absent when
    /// nothing is left of the process.
    pub fn state_and_parent(pid: u32) -> Option<(char, u32)> {
        let stat = std::fs::read_to_string(format!("/proc/{pid}/stat")).ok()?;
        // The second field is the command name in brackets and may itself hold spaces or
        // brackets: the fixed fields start after the last closing one.
        let mut fields = stat.rsplit_once(')')?.1.split_whitespace();
        let state = fields.next()?.chars().next()?;
        Some((state, fields.next()?.parse().ok()?))
    }

    /// Whether a process still runs. One that ended and waits to be collected (a zombie) does
    /// not: in a container without an init process, nobody collects the orphans.
    pub fn runs(pid: u32) -> bool {
        state_and_parent(pid).is_some_and(|(state, _)| state != 'Z')
    }

    /// The running processes whose parent is `parent`.
    pub fn children_of(parent: u32) -> Vec<u32> {
        let entries = std::fs::read_dir("/proc").expect("read /proc");
        entries
            .filter_map(|entry| entry.ok()?.file_name().to_str()?.parse::<u32>().ok())
            .filter(|pid| {
                state_and_parent(*pid).is_some_and(|(state, ppid)| ppid == parent && state != 'Z')
            })
            .collect()
    }

    /// The command line of a process, its arguments separated by spaces.
    pub fn command_line(pid: u32) -> String {
        let raw = std::fs::read(format!("/proc/{pid}/cmdline")).unwrap_or_default();
        String::from_utf8_lossy(&raw).replace('\0', " ")
    }

    pub fn send(signal: Signal, pid: u32) {
        let pid = i32::try_from(pid).ok().and_then(Pid::from_raw).expect("a process identifier");
        kill_process(pid, signal).expect("send the signal");
    }

    /// Ends a process at once, with no chance to do anything.
    pub fn kill(pid: u32) {
        send(Signal::KILL, pid);
    }
}

/// The processes of this machine, as far as these tests need them.
#[cfg(windows)]
mod processes {
    use sysinfo::{Pid, ProcessRefreshKind, ProcessesToUpdate, System, UpdateKind};

    /// The processes that exist now, with their command lines.
    fn now() -> System {
        let mut system = System::new().expect("the list of processes");
        let wanted = ProcessRefreshKind::nothing().with_cmd(UpdateKind::Always);
        system.refresh_processes_specifics(ProcessesToUpdate::All, true, wanted);
        // A list that could not be read is empty, and an empty list would say that every
        // process is gone: this test itself must be in it.
        let this_test = Pid::from_u32(std::process::id());
        assert!(system.process(this_test).is_some(), "the list of processes is incomplete");
        system
    }

    pub fn runs(pid: u32) -> bool {
        now().process(Pid::from_u32(pid)).is_some()
    }

    /// The running processes whose parent is `parent`.
    pub fn children_of(parent: u32) -> Vec<u32> {
        let parent = Some(Pid::from_u32(parent));
        let system = now();
        let children = system.processes().iter().filter(|(_, process)| process.parent() == parent);
        children.map(|(pid, _)| pid.as_u32()).collect()
    }

    /// The command line of a process, its arguments separated by spaces.
    pub fn command_line(pid: u32) -> String {
        let system = now();
        let Some(process) = system.process(Pid::from_u32(pid)) else { return String::new() };
        let args: Vec<_> = process.cmd().iter().map(|arg| arg.to_string_lossy()).collect();
        args.join(" ")
    }

    /// Ends a process at once, with no chance to do anything.
    pub fn kill(pid: u32) {
        let system = now();
        let process = system.process(Pid::from_u32(pid)).expect("the process to kill");
        assert!(process.kill(), "process {pid} could not be killed");
    }
}

#[tokio::test]
async fn the_demo_launch_starts_its_workers_and_restarts_one_that_dies() {
    let demo = Demo::start();
    let workers = demo.six_workers().await;

    // Each child is the simulated worker itself: on Linux, the relay that started it became it.
    for role in ROLES {
        // A space after the role: `--profile image ` is not found in `--profile imagery `.
        let wanted = format!("--profile {role} ");
        let found = workers.iter().filter(|pid| processes::command_line(**pid).contains(&wanted));
        assert_eq!(found.count(), 1, "one process for the {role} worker");
        let log = std::fs::read_to_string(demo.worker_log(role)).expect("the log of the worker");
        assert!(log.contains("mock worker started"), "{role}.log: {log}");
    }

    // A worker that dies is started again, on the same address.
    let victim = workers[0];
    processes::kill(victim);
    demo.wait("the killed worker to be replaced", async || {
        let now = demo.workers();
        now.len() == ROLES.len()
            && !now.contains(&victim)
            && demo.workers_reached().await == ROLES.len()
    })
    .await;
    let log = demo.log();
    assert!(log.contains("worker ended by itself"), "{log}");
}

/// Unix only: Windows has no signal that asks a process to stop, and this test would need one
/// to send (a Ctrl-C event can only be sent with the Windows API, which needs `unsafe`).
#[cfg(target_os = "linux")]
#[tokio::test]
async fn a_control_plane_asked_to_stop_stops_its_workers_and_ends_well() {
    // Its standard input is watched too, and stays open: the wait on it must not keep a
    // control plane stopped by a signal from ending.
    let mut demo = Demo::start_with(&["--stop-when-stdin-closes"], Stdio::piped());
    let workers = demo.six_workers().await;

    processes::send(rustix::process::Signal::TERM, demo.pid());
    let status = demo.ended().await;
    assert!(status.success(), "glaise ended with {status}\n{}", demo.log());
    // Each worker was stopped by its supervisor, and ended in good order itself: the kernel
    // killing them once the control plane is gone would leave neither line.
    assert_eq!(demo.log().matches("worker stopped").count(), ROLES.len(), "{}", demo.log());
    for role in ROLES {
        let log = std::fs::read_to_string(demo.worker_log(role)).expect("the log of the worker");
        assert!(log.contains("mock worker stopped"), "{role}.log: {log}");
    }
    // Stopped by their parent, they were collected by it too: not even a zombie is left.
    let left: Vec<u32> =
        workers.into_iter().filter(|pid| processes::state_and_parent(*pid).is_some()).collect();
    assert!(left.is_empty(), "workers left after a clean stop: {left:?}\n{}", demo.log());
}

/// The clean stop every system has: the program that started the control plane closes the pipe
/// it gave it as standard input. It is how the desktop application stops it.
#[tokio::test]
async fn a_control_plane_whose_standard_input_closes_stops_its_workers_and_ends_well() {
    let mut demo = Demo::start_with(&["--stop-when-stdin-closes"], Stdio::piped());
    // The ready file names the process that was started, and not another one.
    assert_eq!(demo.ready.pid, demo.pid());
    // Said ready, it answers: the first request is not tried again.
    let health = format!("http://{}/healthz", demo.ready.listen);
    let answer = client().get(health).send().await.expect("an answer to the first request");
    assert!(answer.status().is_success(), "{}", answer.status());
    let workers = demo.six_workers().await;
    assert!(demo.glaise.try_wait().expect("the state of glaise").is_none(), "still running");

    drop(demo.glaise.stdin.take().expect("the pipe to glaise"));
    let status = demo.ended().await;
    assert!(status.success(), "glaise ended with {status}\n{}", demo.log());
    assert!(!demo.ready_file().exists(), "the ready file outlived the control plane");
    assert!(demo.log().contains("the standard input was closed"), "{}", demo.log());
    // Each worker was stopped by its supervisor: the system ending them once the control plane
    // is gone would not leave that line.
    assert_eq!(demo.log().matches("worker stopped").count(), ROLES.len(), "{}", demo.log());
    let left: Vec<u32> = workers.into_iter().filter(|pid| processes::runs(*pid)).collect();
    assert!(left.is_empty(), "workers left after a clean stop: {left:?}\n{}", demo.log());
}

/// A request that never ends must not keep running a control plane that was asked to stop:
/// once the program that started it is gone, nobody is left to end it.
#[tokio::test]
async fn a_request_that_never_ends_does_not_keep_a_stopped_control_plane_running() {
    use std::io::{Read, Write};

    let mut demo = Demo::start_with(&["--stop-when-stdin-closes"], Stdio::piped());
    demo.six_workers().await;
    // A request that announces a body and asks before sending it. The server answers "100
    // Continue" when it starts to read that body: the request is then under way, and the body
    // never comes.
    let mut silent = std::net::TcpStream::connect(demo.ready.listen).expect("connect to glaise");
    silent.set_read_timeout(Some(Duration::from_secs(20))).expect("a limit on the wait");
    let request = format!(
        "POST /api/v1/jobs HTTP/1.1\r\nHost: {}\r\nContent-Type: application/json\r\n\
         Content-Length: 100\r\nExpect: 100-continue\r\n\r\n",
        demo.ready.listen
    );
    silent.write_all(request.as_bytes()).expect("send the head of a request");
    let mut answer = [0_u8; 64];
    let read = silent.read(&mut answer).expect("an answer to the head of the request");
    let answer = String::from_utf8_lossy(&answer[..read]);
    assert!(answer.starts_with("HTTP/1.1 100"), "the body was not asked for: {answer}");

    let asked = Instant::now();
    drop(demo.glaise.stdin.take().expect("the pipe to glaise"));
    let status = demo.ended().await;
    let took = asked.elapsed();
    assert!(status.success(), "glaise ended with {status}\n{}", demo.log());
    // It waited for the request, then no longer: within the ten seconds the program that
    // starts it gives it before killing it.
    assert!(demo.log().contains("requests were still under way"), "{}", demo.log());
    assert!(took >= Duration::from_secs(4), "ended after {took:?}: the request held nothing");
    assert!(took < Duration::from_secs(10), "ended after {took:?}\n{}", demo.log());
    assert_eq!(demo.log().matches("worker stopped").count(), ROLES.len(), "{}", demo.log());
    drop(silent);
}

#[tokio::test]
async fn workers_do_not_outlive_a_control_plane_that_is_killed() {
    let mut demo = Demo::start();
    let workers = demo.six_workers().await;

    // Killed: the control plane gets no chance to stop anything itself.
    demo.glaise.kill().expect("kill glaise");
    demo.ended().await;
    demo.wait("the workers to end with the control plane", async || {
        !workers.iter().any(|pid| processes::runs(*pid))
    })
    .await;
}

/// Another `glaise serve` on the library of `demo`, run until it ends. Its standard input is
/// closed from the start and it stops on that: one that does start ends by itself, well.
fn another_on_the_library_of(demo: &Demo, launch: &[&str]) -> std::process::Output {
    Command::new(GLAISE)
        .args(["serve", "--listen", "127.0.0.1:0", "--stop-when-stdin-closes"])
        .args(launch)
        .arg("--data-dir")
        .arg(demo.data_dir.path())
        .env_remove("GLAISE_WORKERS")
        .env_remove("GLAISE_LAUNCH")
        .env_remove("GLAISE_ACCESS_TOKEN")
        .env_remove("GLAISE_READY_FILE")
        .stdin(Stdio::null())
        .output()
        .expect("run glaise")
}

/// What the demo of the archive and the desktop application would do, started one after the
/// other: they keep the same library.
#[tokio::test]
async fn a_second_control_plane_on_the_same_library_refuses_to_start() {
    let mut demo = Demo::start();
    let workers = demo.six_workers().await;

    let second = another_on_the_library_of(&demo, &["--launch", "demo"]);
    assert!(!second.status.success(), "a second control plane ran on the same library");
    let said = String::from_utf8_lossy(&second.stderr);
    assert!(said.contains("another Glaise3D is already running on the library"), "{said}");
    assert!(said.contains(&demo.data_dir.path().display().to_string()), "{said}");
    // It started no worker of its own, and took nothing from the first one.
    assert_eq!(demo.workers(), workers);
    assert_eq!(demo.workers_reached().await, ROLES.len());

    // The library is free once its control plane is gone, even killed, with nothing to clean:
    // the next one starts. Windows gives the lock of a process that ended back when it gets to
    // it, so the next one is given a few tries.
    demo.glaise.kill().expect("kill glaise");
    demo.ended().await;
    let deadline = Instant::now() + Duration::from_secs(5);
    loop {
        let next = another_on_the_library_of(&demo, &[]);
        if next.status.success() {
            break;
        }
        let said = String::from_utf8_lossy(&next.stderr);
        assert!(Instant::now() < deadline, "the library was not given back: {said}");
        tokio::time::sleep(Duration::from_millis(100)).await;
    }
}

#[test]
fn a_control_plane_that_cannot_start_its_workers_never_says_it_is_ready() {
    let data_dir = TempDir::new().expect("temporary data directory");
    // A file stands where the launcher keeps the logs of its workers: it cannot start them.
    std::fs::write(data_dir.path().join("logs"), "").expect("a file in the way");
    let ready_file = data_dir.path().join(READY_FILE);
    let output = Command::new(GLAISE)
        .args(["serve", "--launch", "demo", "--listen", "127.0.0.1:0"])
        .arg("--ready-file")
        .arg(&ready_file)
        .arg("--data-dir")
        .arg(data_dir.path())
        .env_remove("GLAISE_WORKERS")
        .env_remove("GLAISE_ACCESS_TOKEN")
        .output()
        .expect("run glaise");
    assert!(!output.status.success());
    let said = String::from_utf8_lossy(&output.stderr);
    assert!(said.contains("cannot create the log directory"), "{said}");
    assert!(!ready_file.exists(), "said ready, and never served");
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
