//! `glaise`: the command line of the control plane.

use clap::{Parser, Subcommand};
use glaise_server::app::{self, App};
use glaise_server::config::ServeConfig;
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
    // Boxed: the options are many, and the other command carries none.
    Serve(Box<ServeConfig>),
    /// Print the OpenAPI document of the public API (committed as protocol/api-v1.openapi.json).
    Openapi,
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    match Cli::parse().command {
        Command::Openapi => {
            print!("{}", glaise_server::api::openapi_json());
            Ok(())
        }
        Command::Serve(config) => {
            // Colours only when a person is watching: container logs stay plain text.
            let colours = std::io::IsTerminal::is_terminal(&std::io::stdout());
            tracing_subscriber::fmt()
                .with_max_level(tracing::Level::INFO)
                .with_ansi(colours)
                .init();
            let workers: Vec<String> =
                config.workers.iter().map(|worker| worker.name.clone()).collect();
            // Prepared before listening: settings that would expose the application stop the
            // start here, before anything can reach it.
            let listen = config.listen;
            let app = App::new(*config)?;
            let listener = TcpListener::bind(listen).await?;
            let gate = if app.access.required() { "token" } else { "open" };
            tracing::info!(version = glaise_server::VERSION, listen = %listener.local_addr()?, ?workers, gate, "glaise is starting");
            app::serve(app, listener, shutdown_signal()).await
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
