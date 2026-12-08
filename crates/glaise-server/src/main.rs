//! `glaise`: the command line of the control plane.

use std::ffi::OsString;
use std::io::Read;

use clap::{Args, Parser, Subcommand};
use glaise_server::app::{self, App};
use glaise_server::config::ServeConfig;
use glaise_server::launcher::{self, LOGS_DIR, LaunchConfig, Launcher};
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
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    match Cli::parse().command {
        Command::Openapi => {
            print!("{}", glaise_server::api::openapi_json());
            Ok(())
        }
        // Returns only when the worker could not be run.
        Command::RunWorker { parent, command } => Err(launcher::run_worker(parent, &command)),
        Command::Serve(args) => {
            let ServeArgs { mut config, launch: LaunchConfig { launch }, stop_when_stdin_closes } =
                *args;
            // Colours only when a person is watching: container logs stay plain text.
            let colours = std::io::IsTerminal::is_terminal(&std::io::stdout());
            tracing_subscriber::fmt()
                .with_max_level(tracing::Level::INFO)
                .with_ansi(colours)
                .init();
            let plan = launcher::plan(launch, &config)?;
            config.workers = plan.addresses;
            let workers: Vec<String> =
                config.workers.iter().map(|worker| worker.name.clone()).collect();
            let logs_dir = config.data_dir.join(LOGS_DIR);
            // Prepared before listening: settings that would expose the application stop the
            // start here, before anything can reach it.
            let listen = config.listen;
            let app = App::new(config)?;
            let listener = TcpListener::bind(listen).await?;
            // Last, so that no worker is started by a control plane that cannot run.
            let launcher = Launcher::start(plan.processes, &logs_dir)?;
            let gate = if app.access.required() { "token" } else { "open" };
            tracing::info!(version = glaise_server::VERSION, listen = %listener.local_addr()?, ?workers, ?launch, gate, "glaise is starting");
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
                let _ = ask_stop.send(());
            };
            let served = app::serve(app, listener, shutdown).await;
            workers_stopped.await?;
            served
        }
    }
}

/// Completes when the control plane is asked to stop: by a signal, or by its standard input
/// closing when `watch_stdin` says to watch it.
async fn stop_asked_for(watch_stdin: bool) {
    tokio::select! {
        () = stop_signal() => tracing::info!("shutting down"),
        () = stdin_closed(), if watch_stdin => {
            tracing::info!("the standard input was closed: shutting down");
        }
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

/// Completes when the standard input is closed, or cannot be read any more. What is written
/// to it meanwhile is ignored. Nothing is read before the first poll.
///
/// The reading is done on a thread of its own and not through tokio: a read of tokio's standard
/// input that is still waiting keeps the runtime, and so the process, from ending.
async fn stdin_closed() {
    let (closed, wait) = tokio::sync::oneshot::channel::<()>();
    let reader = std::thread::Builder::new().name("glaise-stdin".into()).spawn(move || {
        let mut stdin = std::io::stdin().lock();
        let mut ignored = [0_u8; 256];
        loop {
            match stdin.read(&mut ignored) {
                Ok(0) => break,
                Ok(_) => {}
                Err(error) if error.kind() == std::io::ErrorKind::Interrupted => {}
                // An input that cannot be read will never say that it closed.
                Err(_) => break,
            }
        }
        let _ = closed.send(());
    });
    match reader {
        Ok(_) => drop(wait.await),
        Err(error) => {
            tracing::warn!(%error, "the standard input cannot be watched");
            std::future::pending::<()>().await;
        }
    }
}
