//! Memory and file operations shared by the public API and the engine.

use std::sync::Arc;

use axum::extract::{Path, State};
use axum::http::StatusCode;
use axum::{Json, Router};
use glaise_protocol::api::{ApiError, ChooseBudget, Event, SystemInfo, WorkerInfo};
use glaise_protocol::common::ErrorCode;
use glaise_protocol::worker::{DeleteFilesRequest, FetchRequest, WorkerStatus};
use tokio::task::JoinHandle;

use crate::VERSION;
use crate::api::Failure;
use crate::app::App;
use crate::engine;
use crate::workers::{Entry, WorkerError};

pub(crate) fn routes() -> Router<Arc<App>> {
    use axum::routing::{delete, post, put};
    Router::new()
        .route("/api/v1/system/budget", put(choose_budget))
        .route("/api/v1/workers/{name}/park", post(park))
        .route("/api/v1/workers/{name}/unload", post(unload))
        .route("/api/v1/models/{id}/download", post(download))
        .route("/api/v1/models/{id}/files", delete(delete_files))
}

pub(crate) fn system_info(app: &App) -> SystemInfo {
    let memory = app.memory();
    let budget = memory.budget();
    SystemInfo {
        version: VERSION.to_string(),
        mode: app.registry.mode(),
        workers: app.registry.snapshot(),
        budget: budget.map(|(budget, _)| budget.into()),
        hardware: memory.hardware(),
        budget_origin: budget.map(|(_, origin)| origin),
        engines: app.engines.get().map(crate::engines::EngineManager::snapshot),
    }
}

/// Save the user's budget, or forget it and observe the machine again.
#[utoipa::path(
    put, path = "/api/v1/system/budget", tag = "system", request_body = ChooseBudget,
    responses(
        (status = 200, body = SystemInfo),
        (status = 500, description = "The choice could not be stored", body = ApiError),
    )
)]
pub(crate) async fn choose_budget(
    State(app): State<Arc<App>>,
    Json(request): Json<ChooseBudget>,
) -> Result<Json<SystemInfo>, Failure> {
    let _turn = app.turn.lock().await;
    let detect_again = request.budget.is_none() && app.config.budget().is_none();
    if detect_again {
        // Refresh before saving so cancellation cannot leave the new choice half-applied.
        engine::refresh_workers(&app).await;
    }
    app.store.choose_budget(request.budget)?;
    {
        let mut memory = app.memory();
        memory.chosen = request.budget.map(Into::into);
        if detect_again {
            memory.detect_again(&app.registry.entries(), std::time::Instant::now());
        }
    }
    app.announce(Event::Workers { workers: app.registry.snapshot() });
    app.wake.notify_one();
    Ok(Json(system_info(&app)))
}

/// Move an idle worker's model from VRAM to RAM.
///
/// An error answer of the worker is passed on with its status and its message; a `409` of the
/// worker is answered with the code `busy`.
#[utoipa::path(
    post, path = "/api/v1/workers/{name}/park", tag = "system",
    params(("name" = String, Path, description = "Worker name")),
    responses(
        (status = 200, body = WorkerInfo),
        (status = 404, description = "Unknown worker", body = ApiError),
        (status = 409, description = "The worker is busy", body = ApiError),
        (status = 500, description = "The worker could not move the model, or the control plane failed", body = ApiError),
        (status = 503, description = "The worker does not answer, or not in the protocol", body = ApiError),
        (status = "4XX", description = "Another refusal of the worker, passed on", body = ApiError),
        (status = "5XX", description = "Another failure of the worker, passed on", body = ApiError),
    )
)]
pub(crate) async fn park(
    State(app): State<Arc<App>>,
    Path(name): Path<String>,
) -> Result<Json<WorkerInfo>, Failure> {
    manage_worker(&app, &name, Operation::Park).await.map(Json)
}

/// Release an idle worker's model from memory.
///
/// An error answer of the worker is passed on with its status and its message; a `409` of the
/// worker is answered with the code `busy`.
#[utoipa::path(
    post, path = "/api/v1/workers/{name}/unload", tag = "system",
    params(("name" = String, Path, description = "Worker name")),
    responses(
        (status = 200, body = WorkerInfo),
        (status = 404, description = "Unknown worker", body = ApiError),
        (status = 409, description = "The worker is busy", body = ApiError),
        (status = 500, description = "The worker could not release the model, or the control plane failed", body = ApiError),
        (status = 503, description = "The worker does not answer, or not in the protocol", body = ApiError),
        (status = "4XX", description = "Another refusal of the worker, passed on", body = ApiError),
        (status = "5XX", description = "Another failure of the worker, passed on", body = ApiError),
    )
)]
pub(crate) async fn unload(
    State(app): State<Arc<App>>,
    Path(name): Path<String>,
) -> Result<Json<WorkerInfo>, Failure> {
    manage_worker(&app, &name, Operation::Unload).await.map(Json)
}

/// Download model files. Follow the fetch job in the worker's status.
///
/// An error answer of the worker is passed on with its status and its message; a `409` of the
/// worker is answered with the code `busy`.
#[utoipa::path(
    post, path = "/api/v1/models/{id}/download", tag = "system",
    params(("id" = String, Path, description = "Model identifier")),
    responses(
        (status = 202, body = WorkerInfo),
        (status = 400, description = "Files are not managed", body = ApiError),
        (status = 404, description = "Unknown model", body = ApiError),
        (status = 409, description = "The worker is busy", body = ApiError),
        (status = 500, description = "The worker could not start the download, or the control plane failed", body = ApiError),
        (status = 503, description = "The worker does not answer, or not in the protocol", body = ApiError),
        (status = "4XX", description = "Another refusal of the worker, passed on", body = ApiError),
        (status = "5XX", description = "Another failure of the worker, passed on", body = ApiError),
    )
)]
pub(crate) async fn download(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
) -> Result<(StatusCode, Json<WorkerInfo>), Failure> {
    let task = {
        let _turn = app.turn.lock().await;
        let worker = model_worker(&app, &id)?;
        start_operation(&app, worker, Operation::Fetch(id))?
    };
    Ok((StatusCode::ACCEPTED, Json(wait(task).await?)))
}

/// Delete model files, unloading the model first when it is idle and resident.
///
/// An error answer of the worker is passed on with its status and its message; a `409` of the
/// worker is answered with the code `busy`.
#[utoipa::path(
    delete, path = "/api/v1/models/{id}/files", tag = "system",
    params(("id" = String, Path, description = "Model identifier")),
    responses(
        (status = 200, body = WorkerInfo),
        (status = 400, description = "Files are not managed", body = ApiError),
        (status = 404, description = "Unknown model", body = ApiError),
        (status = 409, description = "The worker is busy, or the model has no files of its own: they are shared with another model", body = ApiError),
        (status = 500, description = "The worker could not unload the model or delete its files, or the control plane failed", body = ApiError),
        (status = 503, description = "The worker does not answer, or not in the protocol", body = ApiError),
        (status = "4XX", description = "Another refusal of the worker, passed on", body = ApiError),
        (status = "5XX", description = "Another failure of the worker, passed on", body = ApiError),
    )
)]
pub(crate) async fn delete_files(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
) -> Result<Json<WorkerInfo>, Failure> {
    let task = {
        let _turn = app.turn.lock().await;
        let worker = model_worker(&app, &id)?;
        start_operation(&app, worker, Operation::Delete(id))?
    };
    wait(task).await.map(Json)
}

async fn manage_worker(
    app: &Arc<App>,
    name: &str,
    operation: Operation,
) -> Result<WorkerInfo, Failure> {
    let task = {
        let _turn = app.turn.lock().await;
        let worker = app.registry.entry(name).ok_or_else(|| not_found("no such worker"))?;
        start_operation(app, worker, operation)?
    };
    wait(task).await
}

fn model_worker(app: &App, id: &str) -> Result<Entry, Failure> {
    app.registry
        .entries()
        .into_iter()
        .find(|entry| entry.model(id).is_some())
        .ok_or_else(|| not_found("no such model"))
}

fn not_found(message: &str) -> Failure {
    Failure::new(StatusCode::NOT_FOUND, ErrorCode::NotFound, message)
}

pub(crate) enum Operation {
    Park,
    Unload,
    Fetch(String),
    Delete(String),
}

impl Operation {
    async fn execute(
        self,
        app: &App,
        worker: &Entry,
        status: &WorkerStatus,
    ) -> Result<(), WorkerError> {
        let url = &worker.url;
        match self {
            Self::Park => {
                app.client.park(url).await?;
            }
            Self::Unload => {
                app.client.unload(url).await?;
            }
            Self::Fetch(model) => {
                let job_id = uuid::Uuid::now_v7().to_string();
                app.client.fetch(url, &FetchRequest { job_id, model: Some(model) }).await?;
            }
            Self::Delete(model) => {
                if status.model.id.as_deref() == Some(&model) {
                    app.client.unload(url).await?;
                }
                app.client.delete_files(url, &DeleteFilesRequest { model: Some(model) }).await?;
            }
        }
        Ok(())
    }
}

type OperationTask = JoinHandle<Result<WorkerInfo, Failure>>;

/// Reserve the worker while the caller holds the engine turn. The HTTP connection may close
/// while the worker is moving memory or deleting files, so the operation owns the reservation.
pub(crate) fn start_operation(
    app: &Arc<App>,
    worker: Entry,
    operation: Operation,
) -> Result<OperationTask, Failure> {
    let status = worker.status.as_ref().ok_or_else(|| {
        Failure::new(
            StatusCode::SERVICE_UNAVAILABLE,
            ErrorCode::WorkerUnavailable,
            "worker unavailable",
        )
    })?;
    let busy = || Failure::new(StatusCode::CONFLICT, ErrorCode::Busy, "the worker is busy");
    // A run that got no answer may be running: a download would replace its result.
    if status.busy || app.moving_models.contains(&worker.name) || worker.unanswered_run.is_some() {
        return Err(busy());
    }
    if let Operation::Fetch(id) | Operation::Delete(id) = &operation
        && !status.files.iter().any(|files| &files.model == id)
    {
        return Err(Failure::new(
            StatusCode::BAD_REQUEST,
            ErrorCode::InvalidParams,
            "the worker does not manage files for this model",
        ));
    }
    if !app.moving_models.begin(&worker.name) {
        return Err(busy());
    }
    let status = status.clone();
    let app = Arc::clone(app);
    Ok(tokio::spawn(async move {
        let result = operation.execute(&app, &worker, &status).await;
        let _turn = app.turn.lock().await;
        // Re-read even on error: unloading may have succeeded before deleting failed.
        let status = app.client.status(&worker.url).await;
        app.registry.update(&worker.name, |entry| entry.status = status.as_ref().ok().cloned());
        app.moving_models.end(&worker.name);
        app.announce(Event::Workers { workers: app.registry.snapshot() });
        app.wake.notify_one();
        result.map_err(worker_failure)?;
        let mut info = worker.info();
        info.status = Some(status.map_err(worker_failure)?);
        Ok(info)
    }))
}

async fn wait(task: OperationTask) -> Result<WorkerInfo, Failure> {
    task.await.map_err(|error| {
        tracing::error!(%error, "worker management task failed");
        Failure::new(
            StatusCode::INTERNAL_SERVER_ERROR,
            ErrorCode::Internal,
            "management task failed",
        )
    })?
}

fn worker_failure(error: WorkerError) -> Failure {
    let status = match &error {
        WorkerError::Unreachable(_) => StatusCode::SERVICE_UNAVAILABLE,
        WorkerError::Refused { status, .. } => {
            StatusCode::from_u16(*status).unwrap_or(StatusCode::BAD_GATEWAY)
        }
    };
    let info = error.info();
    let code = if status == StatusCode::CONFLICT { ErrorCode::Busy } else { info.code };
    Failure::new(status, code, info.message)
}
