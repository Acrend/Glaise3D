//! A worker that speaks worker protocol v1 and fakes its results.
//!
//! It is the reference implementation of the protocol: the no-GPU demo and the tests of the
//! control plane run against it. Delays are simulated (scaled by [`Config::speed`]) and the files
//! it writes are small but real, so everything downstream of a job can be exercised.
//!
//! - [`profile`]: the two kinds of worker it can pretend to be, and their manifests.
//! - [`state`]: the model placement and the job lifecycle.
//! - [`routes`]: the HTTP handlers and the OpenAPI document.
//! - [`tasks`]: what each task simulates and writes.
//! - [`glb`]: a hand-written binary glTF encoder.
//! - [`fbx`]: a stand-in for the FBX file of a rig or of a clip.
//! - [`rigged`]: the same file with a simulated skeleton and a simulated clip.
//! - `png`: a minimal PNG encoder for the simulated pictures that must be PNG files.

mod error;
pub mod fbx;
mod files;
pub mod glb;
mod png;
pub mod profile;
pub mod rigged;
pub mod routes;
pub mod state;
pub mod tasks;

use std::future::Future;
use std::path::PathBuf;

use tokio::net::TcpListener;

pub use profile::ProfileKind;

/// Default capacity of the simulated GPU, in mebibytes.
pub const DEFAULT_VRAM_MB: u32 = 16_384;

/// Everything a worker needs to start.
#[derive(Debug, Clone)]
pub struct Config {
    pub profile: ProfileKind,
    /// Directory shared with the control plane; every artefact is written below it.
    pub data_dir: PathBuf,
    /// Multiplies every simulated delay: 1.0 is realistic, 0.01 makes tests fast.
    pub speed: f32,
    /// Total memory of the simulated GPU, in mebibytes.
    pub vram_total_mb: u32,
}

/// Serve the protocol on `listener` until `shutdown` completes.
///
/// Taking a bound listener lets tests bind port 0 and read back the port.
pub async fn serve(
    listener: TcpListener,
    config: Config,
    shutdown: impl Future<Output = ()> + Send + 'static,
) -> std::io::Result<()> {
    std::fs::create_dir_all(&config.data_dir)?;
    let app = routes::router(state::Shared::new(&config));
    axum::serve(listener, app).with_graceful_shutdown(shutdown).await
}
