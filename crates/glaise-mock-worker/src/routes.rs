//! The HTTP handlers of worker protocol v1 and the OpenAPI document generated from them.

use std::sync::Arc;

use axum::extract::State;
use axum::routing::{get, post};
use axum::{Json, Router};
use glaise_protocol::common::ErrorInfo;
use glaise_protocol::review::Review;
use glaise_protocol::worker::{
    Accepted, Ack, ConfigRequest, DeleteFilesRequest, FetchRequest, LoadRequest, RunRequest,
    WorkerManifest, WorkerStatus, paths,
};
use utoipa::OpenApi;

use crate::error::ApiError;
use crate::state::Shared;

type App = State<Arc<Shared>>;

/// The OpenAPI document of the worker protocol. Schemas come from `glaise-protocol`.
#[derive(OpenApi)]
#[openapi(
    info(
        title = "Glaise3D worker protocol",
        version = "1.2",
        description = "HTTP and JSON between the control plane and one model worker."
    ),
    paths(manifest, status, run, load, fetch, delete_files, cancel, park, unload, config),
    // Carried in the metadata of a result, so no path names it.
    components(schemas(Review))
)]
pub struct ApiDoc;

pub fn router(shared: Arc<Shared>) -> Router {
    Router::new()
        .route(paths::MANIFEST, get(manifest))
        .route(paths::STATUS, get(status))
        .route(paths::RUN, post(run))
        .route(paths::LOAD, post(load))
        .route(paths::FETCH, post(fetch))
        .route(paths::DELETE_FILES, post(delete_files))
        .route(paths::CANCEL, post(cancel))
        .route(paths::PARK, post(park))
        .route(paths::UNLOAD, post(unload))
        .route(paths::CONFIG, post(config))
        .with_state(shared)
}

/// What the worker offers. Constant while it runs.
#[utoipa::path(get, path = "/v1/manifest", responses((status = 200, body = WorkerManifest)))]
async fn manifest(State(shared): App) -> Json<WorkerManifest> {
    Json(shared.manifest().clone())
}

/// Model placement and the current or last job.
#[utoipa::path(get, path = "/v1/status", responses((status = 200, body = WorkerStatus)))]
async fn status(State(shared): App) -> Json<WorkerStatus> {
    Json(shared.status())
}

/// Start a task. The job is followed through `status`.
#[utoipa::path(
    post, path = "/v1/run", request_body = RunRequest,
    responses(
        (status = 200, body = Accepted),
        (status = 400, description = "Unknown task or parameters that do not fit", body = ErrorInfo),
        (status = 409, description = "The worker is busy", body = ErrorInfo),
    )
)]
async fn run(
    State(shared): App,
    Json(request): Json<RunRequest>,
) -> Result<Json<Accepted>, ApiError> {
    shared.start_run(request).map(Json)
}

/// Bring the model to the GPU, as a job.
#[utoipa::path(
    post, path = "/v1/load", request_body = LoadRequest,
    responses(
        (status = 200, body = Accepted),
        (status = 400, description = "Unknown model", body = ErrorInfo),
        (status = 409, description = "The worker is busy", body = ErrorInfo),
    )
)]
async fn load(
    State(shared): App,
    Json(request): Json<LoadRequest>,
) -> Result<Json<Accepted>, ApiError> {
    shared.start_load(request).map(Json)
}

/// Download a model's files without loading it.
#[utoipa::path(
    post, path = "/v1/fetch", request_body = FetchRequest,
    responses(
        (status = 200, body = Accepted),
        (status = 400, description = "Unknown model", body = ErrorInfo),
        (status = 409, description = "The worker is busy", body = ErrorInfo),
    )
)]
async fn fetch(
    State(shared): App,
    Json(request): Json<FetchRequest>,
) -> Result<Json<Accepted>, ApiError> {
    shared.start_fetch(request).map(Json)
}

/// Delete a model's local files.
#[utoipa::path(
    post, path = "/v1/files/delete", request_body = DeleteFilesRequest,
    responses(
        (status = 200, body = Ack),
        (status = 400, description = "Unknown model", body = ErrorInfo),
        (status = 409, description = "The worker is busy or the model is loaded", body = ErrorInfo),
    )
)]
async fn delete_files(
    State(shared): App,
    Json(request): Json<DeleteFilesRequest>,
) -> Result<Json<Ack>, ApiError> {
    shared.delete_files(request).map(Json)
}

/// Stop the running job at its next checkpoint. Does nothing when no job runs.
#[utoipa::path(post, path = "/v1/cancel", responses((status = 200, body = Ack)))]
async fn cancel(State(shared): App) -> Json<Ack> {
    Json(shared.cancel())
}

/// Move the model from VRAM to RAM.
#[utoipa::path(
    post, path = "/v1/park",
    responses((status = 200, body = Ack), (status = 409, description = "The worker is busy", body = ErrorInfo))
)]
async fn park(State(shared): App) -> Result<Json<Ack>, ApiError> {
    shared.park().await.map(Json)
}

/// Drop the model from memory.
#[utoipa::path(
    post, path = "/v1/unload",
    responses((status = 200, body = Ack), (status = 409, description = "The worker is busy", body = ErrorInfo))
)]
async fn unload(State(shared): App) -> Result<Json<Ack>, ApiError> {
    shared.unload().map(Json)
}

/// Set the memory budgets the worker must stay within.
#[utoipa::path(post, path = "/v1/config", request_body = ConfigRequest, responses((status = 200, body = Ack)))]
async fn config(State(shared): App, Json(request): Json<ConfigRequest>) -> Json<Ack> {
    Json(shared.configure(request))
}
