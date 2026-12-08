//! `glaise`: the command line of the control plane.

use std::ffi::OsString;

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
            let ServeArgs { mut config, launch: LaunchConfig { launch } } = *args;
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
                shutdown_signal().await;
                let _ = ask_stop.send(());
            };
            let served = app::serve(app, listener, shutdown).await;
            workers_stopped.await?;
            served
        }
    }
}

/// Completes on Ctrl-C or, in a container, on the SIGTERM that `docker stop` sends.
async fn shutdown_signal() {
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
    tracing::info!("shutting down");
}
