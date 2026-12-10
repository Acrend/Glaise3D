//! Ties the life of the worker processes to the life of the control plane.
//!
//! A control plane that stops in good order stops its workers first. One that is killed, or
//! that crashes, cannot: without more, its workers would stay behind, holding their ports and,
//! for real ones, the memory of the GPU.
//!
//! On Linux the kernel can kill a process when its parent dies (`PR_SET_PDEATHSIG`), but the
//! process has to ask for it itself, after its creation and before it becomes the worker. So
//! the control plane does not start the worker directly. It starts itself again as a short
//! relay, `glaise run-worker`, which asks the kernel for that signal and then *becomes* the
//! worker (`exec`): same process, same identifier, no process left in between.
//!
//! Three details of that signal matter:
//!
//! - it is sent when the *thread* that created the process ends, so the launcher creates every
//!   worker from one thread that lives as long as they do;
//! - it covers the worker, not the processes the worker starts itself;
//! - the kernel forgets it when the program run changes user or has file capabilities, which no
//!   worker does.
//!
//! On Windows the means is a job object: a set of processes that the system ends when the last
//! handle on the job is closed. The control plane holds the only handle and puts each worker in
//! the job just after its start, so the system closes the handle, and ends the workers, when
//! the control plane ends in any way. A job covers the processes a worker starts too. The one
//! gap is a control plane killed between the start of a worker and its entry in the job.
//!
//! On other systems (macOS) nothing ties the workers: a control plane that is killed there
//! leaves them running.

use std::ffi::OsString;
use std::io;
#[cfg(target_os = "linux")]
use std::path::PathBuf;

use tokio::process::{Child, Command};

use super::WorkerProcess;

/// Name of the hidden command of `glaise` that becomes a worker.
pub const RELAY_COMMAND: &str = "run-worker";

/// What starting a tied worker needs.
pub struct Lifeline {
    /// The executable of the control plane itself, started again as the relay.
    #[cfg(target_os = "linux")]
    own_executable: PathBuf,
    /// The job the workers are put in. Dropping it closes its only handle, which ends whatever
    /// worker is left: the launcher drops it after it has stopped them all.
    #[cfg(windows)]
    job: win32job::Job,
}

/// `CREATE_NEW_PROCESS_GROUP` of the Windows API: Ctrl-C in the console of the control plane
/// is not sent to the worker.
#[cfg(windows)]
const NEW_PROCESS_GROUP: u32 = 0x0000_0200;
/// `CREATE_NO_WINDOW` of the Windows API: a control plane started without a console (by the
/// desktop application) must not open one for each worker.
#[cfg(windows)]
const NO_WINDOW: u32 = 0x0800_0000;

impl Lifeline {
    #[cfg(target_os = "linux")]
    pub fn new() -> io::Result<Self> {
        Ok(Self { own_executable: std::env::current_exe()? })
    }

    #[cfg(windows)]
    pub fn new() -> io::Result<Self> {
        let mut limits = win32job::ExtendedLimitInfo::new();
        limits.limit_kill_on_job_close();
        let job = win32job::Job::create_with_limit_info(&limits).map_err(io::Error::other)?;
        Ok(Self { job })
    }

    #[cfg(not(any(target_os = "linux", windows)))]
    pub fn new() -> io::Result<Self> {
        Ok(Self {})
    }

    /// The command that starts `worker`, tied to this process where the system allows it.
    pub fn command(&self, worker: &WorkerProcess) -> Command {
        #[cfg(target_os = "linux")]
        let mut command = {
            let mut relay = Command::new(&self.own_executable);
            relay
                .arg(RELAY_COMMAND)
                .arg("--parent")
                .arg(std::process::id().to_string())
                .arg("--")
                .arg(&worker.program)
                .args(&worker.args);
            relay
        };
        #[cfg(not(target_os = "linux"))]
        let mut command = {
            let mut direct = Command::new(&worker.program);
            direct.args(&worker.args);
            direct
        };
        // A worker has no use for the token that opens the application to other machines.
        command.env_remove("GLAISE_ACCESS_TOKEN");
        command.envs(worker.env.iter().map(|(name, value)| (name, value)));
        // A group of its own: Ctrl-C in a terminal is sent to every process of the group in
        // front, and the workers must not stop by themselves under a control plane that is
        // about to stop them in order.
        #[cfg(unix)]
        command.process_group(0);
        #[cfg(windows)]
        command.creation_flags(NEW_PROCESS_GROUP | NO_WINDOW);
        command
    }

    /// Ties a worker that has just been started, on the systems where that is done from
    /// outside the worker (Windows). Elsewhere the worker is already tied, or cannot be.
    pub fn tie(&self, child: &Child) -> io::Result<()> {
        #[cfg(windows)]
        if let Some(process) = child.raw_handle() {
            // The job takes the handle as a number.
            self.job.assign_process(process as isize).map_err(io::Error::other)?;
        }
        #[cfg(not(windows))]
        let _ = child;
        Ok(())
    }
}

/// The body of `glaise run-worker`: ties this process to the control plane that started it,
/// then becomes the worker. Returns only when that failed.
///
/// `parent` is the process identifier of the control plane; `command` the worker's program
/// followed by its arguments.
#[cfg(target_os = "linux")]
pub fn run_worker(parent: u32, command: &[OsString]) -> anyhow::Error {
    use std::os::unix::process::CommandExt;

    use rustix::process::{Signal, getppid, set_parent_process_death_signal};

    let Some((program, args)) = command.split_first() else {
        return anyhow::anyhow!("no worker program was given");
    };
    if let Err(error) = set_parent_process_death_signal(Some(Signal::KILL)) {
        return anyhow::Error::new(error).context("cannot tie the worker to the control plane");
    }
    // The control plane may have died before the line above took effect: the kernel would then
    // never send the signal. Its parent is no longer the control plane in that case.
    let parent_now = getppid().map(|pid| pid.as_raw_nonzero().get());
    if parent_now.map(i64::from) != Some(i64::from(parent)) {
        return anyhow::anyhow!("the control plane that started this worker is gone");
    }
    // The tie outlives `exec`: the worker inherits it with the process.
    let error = std::process::Command::new(program).args(args).exec();
    anyhow::Error::new(error)
        .context(format!("cannot run the worker {}", PathBuf::from(program).display()))
}

#[cfg(not(target_os = "linux"))]
pub fn run_worker(_parent: u32, _command: &[OsString]) -> anyhow::Error {
    anyhow::anyhow!("the worker relay exists only on Linux")
}

/// Asks a worker to stop in good order: SIGTERM where there is one. Elsewhere (Windows has no
/// such signal), and when the signal cannot be sent, the process is ended at once.
pub fn ask_to_stop(child: &mut Child) {
    #[cfg(unix)]
    {
        use rustix::process::{Pid, Signal, kill_process};

        // `id` is absent once the process has ended and been collected: nothing to signal, and
        // its number may already belong to another process.
        let pid = child.id().and_then(|id| i32::try_from(id).ok()).and_then(Pid::from_raw);
        if pid.is_some_and(|pid| kill_process(pid, Signal::TERM).is_ok()) {
            return;
        }
    }
    let _ = child.start_kill();
}
