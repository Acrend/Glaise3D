//! `glaise`: the command line of the control plane.

use std::ffi::OsString;
use std::io::Read;
use std::path::PathBuf;

use clap::{Args, Parser, Subcommand};
use glaise_server::app::{self, App};
use glaise_server::config::ServeConfig;
use glaise_server::engines::EngineManager;
use glaise_server::launcher::{self, LOGS_DIR, Launch, LaunchConfig, Launcher};
use glaise_server::ready::ReadyFile;
use tokio::net::TcpListener;

#[derive(Parser)]
#[command(name = "glaise", version = glaise_server::VERSION, about = "Glaise3D control plane")]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Run the API server, the job queue and the interface.
    // Boxed: the options are many, and the other commands carry few.
    Serve(Box<ServeArgs>),
    /// Print the OpenAPI document of the public API (committed as protocol/api-v1.openapi.json).
    Openapi,
    /// Become a worker tied to the control plane that started it. Used by the launcher of
    /// `serve`, not meant to be typed.
    #[command(name = launcher::RELAY_COMMAND, hide = true)]
    RunWorker {
        /// Process identifier of the control plane.
        #[arg(long)]
        parent: u32,
        /// The program of the worker, then its arguments.
        #[arg(last = true, required = true)]
        command: Vec<OsString>,
    },
}

#[derive(Args)]
struct ServeArgs {
    #[command(flatten)]
    config: ServeConfig,
    #[command(flatten)]
    launch: LaunchConfig,

    /// Stop, as on Ctrl-C, when the standard input is closed. For a program that starts glaise
    /// and keeps the other end of a pipe, as the desktop application does: closing the pipe
    /// asks for a clean stop on every system (Windows has no SIGTERM), and the pipe closes by
    /// itself when that program dies. Not for a terminal, a container or a service: there the
    /// standard input is often closed from the start.
    #[arg(long, env = "GLAISE_STOP_WHEN_STDIN_CLOSES")]
    stop_when_stdin_closes: bool,

    /// Write, once the control plane listens, a file that says where and which process it is:
    /// one line of JSON, `{"listen":"127.0.0.1:7900","pid":4242}`, removed when a stop is asked
    /// for. For a program that starts glaise and must know when the interface can be loaded,
    /// and from where: with `--listen 127.0.0.1:0` the port is one the system chose. The path
    /// must be a new one for each start.
    #[arg(long, env = "GLAISE_READY_FILE", value_name = "PATH")]
    ready_file: Option<PathBuf>,
}

fn main() -> anyhow::Result<()> {
    let command = Cli::parse().command;
    let runtime = tokio::runtime::Builder::new_multi_thread().enable_all().build()?;
    let result = runtime.block_on(run(command));
    // Not dropped: dropping the runtime waits for whatever still runs on its threads (a request
    // that did not end in time, a copy of files under way), with no limit. A control plane that
    // was asked to stop, and has stopped its workers, ends now; the system ends the rest with it.
    runtime.shutdown_background();
    result
}

async fn run(command: Command) -> anyhow::Result<()> {
    match command {
        Command::Openapi => {
            print!("{}", glaise_server::api::openapi_json());
            Ok(())
        }
        // Returns only when the worker could not be run.
        Command::RunWorker { parent, command } => Err(launcher::run_worker(parent, &command)),
        Command::Serve(args) => {
            let ServeArgs { mut config, launch, stop_when_stdin_closes, ready_file } = *args;
            // Colours only when a person is watching: container logs stay plain text.
            let colours = std::io::IsTerminal::is_terminal(&std::io::stdout());
            tracing_subscriber::fmt()
                .with_max_level(tracing::Level::INFO)
                .with_ansi(colours)
                .init();
            let plan = launcher::plan(&launch, &config)?;
            // Engines are installed from the interface only when the control plane starts its
            // workers from them.
            let local = match launch.launch {
                Launch::Local => Some((launch.places(&config.data_dir)?.absolute()?, launch.uv())),
                Launch::External | Launch::Demo => None,
            };
            let launch = launch.launch;
            config.workers = plan.addresses;
            let workers: Vec<String> =
                config.workers.iter().map(|worker| worker.name.clone()).collect();
            let logs_dir = config.data_dir.join(LOGS_DIR);
            // Prepared before listening: settings that would expose the application stop the
            // start here, before anything can reach it.
            let listen = config.listen;
            let app = App::new(config)?;
            let listener = TcpListener::bind(listen).await?;
            let listens_on = listener.local_addr()?;
            // Last, so that no worker is started by a control plane that cannot run.
            let launcher = Launcher::start(plan.processes, &logs_dir, local.is_some())?;
            if let (Some((places, uv)), Some(workers)) = (local, launcher.workers()) {
                let _ = app.engines.set(EngineManager::new(places, uv, workers));
            }
            // Said only now that nothing can stop the start any more: who reads the file may
            // connect at once. A control plane that cannot say it is of no use to who waits.
            let written = ready_file.as_deref().map(|path| ReadyFile::write(path, listens_on));
            let ready = match written.transpose() {
                Ok(ready) => ready,
                Err(error) => {
                    launcher.stop().await;
                    return Err(error);
                }
            };
            let gate = if app.access.required() { "token" } else { "open" };
            tracing::info!(version = glaise_server::VERSION, listen = %listens_on, ?workers, ?launch, gate, "glaise is starting");
            // The workers are stopped as soon as a stop is asked, while the server lets its
            // requests end: a request that never ends must not keep them running. They are
            // stopped too when the server ends by itself: the sender is then dropped.
            let (ask_stop, stop_asked) = tokio::sync::oneshot::channel::<()>();
            let workers_stopped = tokio::spawn(async move {
                let _ = stop_asked.await;
                launcher.stop().await;
            });
            let shutdown = async move {
                stop_asked_for(stop_when_stdin_closes).await;
                // No longer ready: the file goes before the server stops listening.
                drop(ready);
                let _ = ask_stop.send(());
            };
            let served = app::serve(app.clone(), listener, shutdown).await;
            workers_stopped.await?;
            // Only now: the library stays this control plane's while a worker it started may
            // still write there.
            drop(app);
            served
        }
    }
}

/// Completes when the control plane is asked to stop: by a signal, or by its standard input
/// closing when `watch_stdin` says to watch it.
async fn stop_asked_for(watch_stdin: bool) {
    tokio::select! {
        () = stop_signal() => tracing::info!("shutting down"),
        () = stdin_closed(), if watch_stdin => {}
    }
}

/// Completes on Ctrl-C or, in a container, on the SIGTERM that `docker stop` sends.
async fn stop_signal() {
    let interrupt = tokio::signal::ctrl_c();
    #[cfg(unix)]
    {
        use tokio::signal::unix::{SignalKind, signal};
        match signal(SignalKind::terminate()) {
            Ok(mut terminate) => {
                tokio::select! {
                    _ = interrupt => {}
                    _ = terminate.recv() => {}
                }
            }
            Err(_) => drop(interrupt.await),
        }
    }
    #[cfg(not(unix))]
    drop(interrupt.await);
}

/// Completes when the standard input is closed, or cannot be read any more, and says which in
/// the log. What is written to it meanwhile is ignored. Nothing is read before the first poll.
///
/// The reading is done on a thread of its own and not through tokio: a read of tokio's standard
/// input that is still waiting keeps the runtime, and so the process, from ending.
async fn stdin_closed() {
    let (ended, wait) = tokio::sync::oneshot::channel::<std::io::Result<()>>();
    let reader = std::thread::Builder::new().name("glaise-stdin".into()).spawn(move || {
        let _ = ended.send(read_to_the_end(&mut std::io::stdin().lock()));
    });
    if let Err(error) = reader {
        tracing::warn!(%error, "the standard input cannot be watched");
        return std::future::pending().await;
    }
    match wait.await {
        Ok(Err(error)) => {
            // It will never say that it closed: the program at the other end cannot be heard.
            tracing::warn!(%error, "the standard input cannot be read: shutting down");
        }
        _ => tracing::info!("the standard input was closed: shutting down"),
    }
}

/// Reads `input` until it ends, and forgets what it read.
fn read_to_the_end(input: &mut impl Read) -> std::io::Result<()> {
    let mut ignored = [0_u8; 256];
    loop {
        match input.read(&mut ignored) {
            Ok(0) => return Ok(()),
            Ok(_) => {}
            Err(error) if error.kind() == std::io::ErrorKind::Interrupted => {}
            // A pipe that was given in non-blocking mode has nothing to read yet: that is not
            // its end. Look again in a moment.
            Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                std::thread::sleep(std::time::Duration::from_millis(200));
            }
            Err(error) => return Err(error),
        }
    }
}

#[cfg(test)]
mod tests {
    use std::io::{Error, ErrorKind};

    use super::*;

    /// An input that answers what the test lists, one answer per read, then ends.
    struct Scripted(Vec<std::io::Result<usize>>);

    impl Read for Scripted {
        fn read(&mut self, _buffer: &mut [u8]) -> std::io::Result<usize> {
            if self.0.is_empty() { Ok(0) } else { self.0.remove(0) }
        }
    }

    #[test]
    fn an_input_is_read_to_its_end_whatever_is_written_to_it() {
        let mut input = Scripted(vec![Ok(12), Ok(1)]);
        assert!(read_to_the_end(&mut input).is_ok());
        assert!(input.0.is_empty());
    }

    #[test]
    fn a_read_that_would_block_or_was_interrupted_is_not_the_end() {
        let mut input = Scripted(vec![
            Err(Error::from(ErrorKind::WouldBlock)),
            Err(Error::from(ErrorKind::Interrupted)),
            Ok(3),
        ]);
        assert!(read_to_the_end(&mut input).is_ok());
        assert!(input.0.is_empty(), "every answer was read before the end");
    }

    #[test]
    fn an_input_that_cannot_be_read_is_an_error_and_not_an_end() {
        let mut input = Scripted(vec![Err(Error::from(ErrorKind::BrokenPipe))]);
        let error = read_to_the_end(&mut input).expect_err("an error");
        assert_eq!(error.kind(), ErrorKind::BrokenPipe);
    }
}
