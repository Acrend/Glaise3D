//! The control plane of Glaise3D.
//!
//! It owns the job queue, decides which worker runs what and when, keeps the record of every
//! job, and serves the public API and the interface. It contains no model code: anything that
//! needs a model, a GPU tensor or Blender lives in a worker.
//!
//! - [`config`]: command-line options and environment variables.
//! - [`store`]: jobs in SQLite.
//! - [`workers`]: what is known of each worker, and the HTTP client that talks to them.
//! - [`engine`]: the loop that follows running jobs and starts waiting ones.
//! - [`engines`]: the engines of the workers started without Docker, installed from the
//!   interface.
//! - [`api`]: the public HTTP API and its OpenAPI document.
//! - [`access`]: the access gate in front of the API, when the application is opened to another
//!   machine.
//! - [`hugging_face`]: the Hugging Face token the user may enter in the interface.
//! - [`launcher`]: who starts the workers, and the processes of those started here.
//! - [`library_lock`]: one control plane per library.
//! - [`app`]: shared state and start-up.
//!
//! The rules themselves (job states, scheduling, memory planning) are in `glaise-core`.

pub mod access;
pub mod api;
pub mod app;
mod chain;
pub mod config;
pub mod engine;
pub mod engines;
pub mod hugging_face;
pub mod launcher;
pub mod library_lock;
mod management;
mod memory;
mod prototype;
pub mod ready;
pub mod store;
pub mod workers;

/// Product version, from `version.txt` at the root of the repository (0.0.0 in the
/// sources; the build of a released image writes the version of its tag there).
pub const VERSION: &str = include_str!("../../../version.txt").trim_ascii();
