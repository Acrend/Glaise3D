//! The HTTP handlers of worker protocol v1 and the OpenAPI document generated from them.

use std::sync::Arc;

use axum::extract::{Request, State};
use axum::http::Method;
use axum::http::header::{CONTENT_LENGTH, CONTENT_TYPE, ORIGIN, TRANSFER_ENCODING};
use axum::middleware::{Next, from_fn};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use glaise_protocol::common::ErrorInfo;
use glaise_protocol::review::Review;
use glaise_protocol::worker::{
    Accepted, Ack, ConfigRequest, DeleteFilesRequest, FetchRequest, LoadRequest, RunRequest,
    WorkerManifest, WorkerStatus, paths,
};
use utoipa::openapi::schema::Ref;
use utoipa::openapi::{ContentBuilder, ResponseBuilder};
use utoipa::{Modify, OpenApi};

use crate::error::ApiError;
use crate::state::Shared;

type App = State<Arc<Shared>>;

/// The OpenAPI document of the worker protocol. Schemas come from `glaise-protocol`.
#[derive(OpenApi)]
#[openapi(
    info(
        title = "Glaise3D worker protocol",
        version = "1.4",
        description = "HTTP and JSON between the control plane and one model worker.\n\nOnly the control plane may call a worker. Every operation answers 403 (forbidden) to a request that carries an Origin header, which browsers add and the control plane never sends, and a POST answers 415 (invalid_params) when it carries a body or a Content-Type that is not application/json."
    ),
    paths(manifest, status, run, load, fetch, delete_files, cancel, park, unload, config),
    // Carried in the metadata of a result, so no path names it.
    components(schemas(Review)),
    modifiers(&RefusedWebPages)
)]
pub struct ApiDoc;

/// Adds to every operation the answers of [`refuse_web_pages`]: 403 to all, 415 to the POSTs.
struct RefusedWebPages;

impl Modify for RefusedWebPages {
    fn modify(&self, openapi: &mut utoipa::openapi::OpenApi) {
        let error = |description: &str| {
            let body = ContentBuilder::new().schema(Some(Ref::from_schema_name("ErrorInfo")));
            ResponseBuilder::new()
                .description(description)
                .content("application/json", body.build())
                .build()
        };
        let page = "Sent with an Origin header: a web page, not the control plane";
        let not_json = "A body, or a Content-Type, that is not application/json";
        for item in openapi.paths.paths.values_mut() {
            for operation in [item.get.as_mut(), item.post.as_mut()].into_iter().flatten() {
                operation.responses.responses.insert("403".into(), error(page).into());
            }
            if let Some(operation) = item.post.as_mut() {
                operation.responses.responses.insert("415".into(), error(not_json).into());
            }
        }
    }
}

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
        .layer(from_fn(refuse_web_pages))
        .with_state(shared)
}

/// Refuses a request that could come from a web page rather than from the control plane.
///
/// A browser adds `Origin` to every write a page sends to another site, and the control plane
/// never sends one. A page may send a body without asking first only as `text/plain`, a form or a
/// file upload, so a body must say `application/json`. The SDK applies the same rule
/// (`refuse_web_pages` in `workers/sdk/src/glaise_worker/server.py`).
async fn refuse_web_pages(request: Request, next: Next) -> Response {
    let headers = request.headers();
    if headers.contains_key(ORIGIN) {
        return ApiError::forbidden("a worker answers the control plane, not a web page")
            .into_response();
    }
    if request.method() == Method::POST {
        let content_type = headers.get(CONTENT_TYPE).map(|value| value.to_str().unwrap_or(""));
        let has_body = headers.contains_key(TRANSFER_ENCODING)
            || headers
                .get(CONTENT_LENGTH)
                .and_then(|value| value.to_str().ok()?.parse::<u64>().ok())
                .is_some_and(|length| length > 0);
        let json = content_type.is_some_and(|value| {
            let media_type = value.split(';').next().unwrap_or("").trim();
            media_type.eq_ignore_ascii_case("application/json")
        });
        if (content_type.is_some() || has_body) && !json {
            return ApiError::not_json("the body of a request must be application/json")
                .into_response();
        }
    }
    next.run(request).await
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
