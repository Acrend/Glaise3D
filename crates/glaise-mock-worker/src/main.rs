//! Command line of the mock worker: `serve` runs it, `openapi` prints the protocol document.

use std::net::SocketAddr;
use std::path::PathBuf;

use anyhow::{Context, bail};
use clap::{Args, Parser, Subcommand};
use glaise_mock_worker::routes::ApiDoc;
use glaise_mock_worker::{Config, DEFAULT_VRAM_MB, ProfileKind, serve};
use tokio::net::TcpListener;
use utoipa::OpenApi;

#[derive(Parser)]
#[command(version, about = "A worker that speaks worker protocol v1 and fakes its results")]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Run the worker.
    Serve(ServeArgs),
    /// Print the OpenAPI document of the worker protocol as JSON.
    Openapi,
}

#[derive(Args)]
struct ServeArgs {
    /// Address to listen on: this machine only unless told otherwise, since a worker has no
    /// access control. Compose and the demo launcher set it.
    #[arg(long, env = "GLAISE_WORKER_LISTEN", default_value = "127.0.0.1:8000")]
    listen: SocketAddr,
    /// Which worker to pretend to be.
    #[arg(long, env = "GLAISE_WORKER_PROFILE")]
    profile: ProfileKind,
    /// Data directory shared with the control plane; results are written below it.
    #[arg(long, env = "GLAISE_DATA_DIR")]
    data_dir: PathBuf,
    /// Multiplier of every simulated delay: 1 is realistic, 0.01 is fast.
    #[arg(long, env = "GLAISE_MOCK_SPEED", default_value_t = 1.0)]
    speed: f32,
    /// Capacity of the simulated GPU, in mebibytes.
    #[arg(long, env = "GLAISE_MOCK_VRAM_TOTAL_MB", default_value_t = DEFAULT_VRAM_MB)]
    vram_total_mb: u32,
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    match Cli::parse().command {
        Command::Openapi => {
            println!("{}", ApiDoc::openapi().to_pretty_json()?);
            Ok(())
        }
        Command::Serve(args) => run(args).await,
    }
}

async fn run(args: ServeArgs) -> anyhow::Result<()> {
    if !(args.speed.is_finite() && args.speed > 0.0) {
        bail!("--speed must be a positive number, got {}", args.speed);
    }
    // Colours only when a person is watching: container logs stay plain text.
    let colours = std::io::IsTerminal::is_terminal(&std::io::stdout());
    tracing_subscriber::fmt().with_max_level(tracing::Level::INFO).with_ansi(colours).init();

    let listener = TcpListener::bind(args.listen)
        .await
        .with_context(|| format!("cannot listen on {}", args.listen))?;
    tracing::info!(listen = %args.listen, profile = ?args.profile, speed = args.speed, "mock worker started");
    let config = Config {
        profile: args.profile,
        data_dir: args.data_dir,
        speed: args.speed,
        vram_total_mb: args.vram_total_mb,
    };
    serve(listener, config, shutdown_signal()).await?;
    tracing::info!("mock worker stopped");
    Ok(())
}

/// Completes on Ctrl-C or, on Unix, on the SIGTERM that `docker stop` sends. Windows has no
/// SIGTERM: Ctrl-C is the way out there.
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
            // Without a SIGTERM handler, Ctrl-C is the only way out.
            Err(_) => drop(interrupt.await),
        }
    }
    #[cfg(not(unix))]
    drop(interrupt.await);
}
