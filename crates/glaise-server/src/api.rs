//! The public HTTP API, version 1, and its OpenAPI document.
//!
//! Handlers stay thin: they check the request, read or write the store, wake the engine and
//! answer. Whatever takes time happens in the engine, and reaches clients through the event stream.

use std::convert::Infallible;
use std::sync::Arc;

use axum::body::Bytes;
use axum::extract::rejection::BytesRejection;
use axum::extract::{DefaultBodyLimit, Path, Query, State};
use axum::http::header::{
    CONTENT_SECURITY_POLICY, REFERRER_POLICY, X_CONTENT_TYPE_OPTIONS, X_FRAME_OPTIONS,
};
use axum::http::{HeaderMap, HeaderValue, StatusCode};
use axum::middleware::{from_fn, from_fn_with_state};
use axum::response::sse::{Event as SseEvent, KeepAlive, Sse};
use axum::response::{IntoResponse, Response};
use axum::routing::{any, get, post};
use axum::{Json, Router};
use futures_util::stream::{self, Stream, StreamExt};
use glaise_core::chain::{all_steps, check_plan};
use glaise_core::job::JobEvent;
use glaise_core::model::{model_param, select_model};
use glaise_core::picture;
use glaise_protocol::api::{
    ApiError, CONTROL_PLANE, CreateJob, Creation, CreationList, CreationOrder, Deleted, Event,
    IMPORT_IMAGE_TASK, Job, JobList, JobState, ModelFilter, PictureOrigin, SystemInfo, TaskList,
};
use glaise_protocol::common::{Artefact, ErrorCode, ErrorInfo, Lane, TaskResult, TimestampMs};
use glaise_protocol::review::Review;
use serde::Deserialize;
use tokio_stream::wrappers::BroadcastStream;
use tower_http::services::{ServeDir, ServeFile};
use tower_http::set_header::SetResponseHeaderLayer;
use tower_http::trace::TraceLayer;
use utoipa::{IntoParams, OpenApi};

use crate::app::App;
use crate::config::JOBS_DIR;
use crate::store::{LibraryQuery, LineDeletion, StoreError};
use crate::{access, chain, engine, management};

const DEFAULT_LIST_LIMIT: u32 = 100;
const MAX_LIST_LIMIT: u32 = 500;
/// The largest picture a user may bring. A 50-megapixel photograph as PNG stays below it.
const MAX_PICTURE_BYTES: usize = 64 * 1024 * 1024;
/// What is kept of the name of an imported file: it is shown, never used as a path.
const MAX_FILE_NAME_CHARS: usize = 200;

/// What a page of the interface may load, sent with every answer but the job files, which keep
/// their own stricter policy. `frame-ancestors 'none'` stops another site from showing the
/// studio in a frame and tricking the user into clicking in it. The viewer reads the textures
/// of a model through `blob:` and `data:` addresses, and the fonts carry small `data:` files.
/// Styles stay `'unsafe-inline'`: Svelte writes `style` attributes. Inline scripts are allowed
/// here, but the interface narrows `script-src` with a `<meta>` tag that lists the hash of its
/// one start-up script (ui/vite.config.ts): a browser enforces both policies.
const PAGE_POLICY: &str = "default-src 'self'; script-src 'self' 'unsafe-inline'; \
    style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; font-src 'self' data:; \
    connect-src 'self' blob: data:; object-src 'none'; base-uri 'none'; form-action 'self'; \
    frame-ancestors 'none'";

#[derive(OpenApi)]
#[openapi(
    info(
        title = "Glaise3D API",
        version = "1.0",
        description = "Public API of the Glaise3D control plane. Generated from the Rust types in crates/glaise-protocol; do not edit by hand.\n\nWhen the control plane was started with an access token, every path but /api/v1/access answers 401 (unauthorized) without the session cookie that POST /api/v1/access gives. Gate on or off, a request that changes something and whose Origin names another host than its Host answers 403 (forbidden).\n\nWithout an access token, every path under /api answers 403 (forbidden), reads included, unless Host names localhost, a loopback address or a name listed in GLAISE_ALLOWED_HOSTS, on any port (DNS rebinding, ADR 0041). A client that reaches this machine under another name must add that name to GLAISE_ALLOWED_HOSTS."
    ),
    paths(
        crate::access::access_state,
        crate::access::enter,
        crate::access::leave,
        system,
        crate::hugging_face::state,
        crate::hugging_face::set,
        crate::hugging_face::forget,
        management::choose_budget,
        management::park,
        management::unload,
        management::download,
        management::delete_files,
        crate::engines::install,
        crate::engines::remove,
        tasks,
        list_jobs,
        create_job,
        get_job,
        delete_job,
        cancel_job,
        import_image,
        list_creations,
        get_creation,
        crate::prototype::status,
        crate::prototype::import,
        events
    ),
    // Types that only appear in query parameters are not collected from the paths.
    components(schemas(PictureOrigin, ModelFilter, CreationOrder, Review))
)]
pub struct ApiDoc;

/// The OpenAPI document of this API, as committed under `protocol/`.
pub fn openapi_json() -> String {
    let mut json = ApiDoc::openapi().to_pretty_json().expect("the OpenAPI document is plain data");
    json.push('\n');
    json
}

pub fn router(app: Arc<App>) -> Router {
    // Job files come from models and, one day, from imported libraries: they are never trusted
    // as pages. Opened directly, an SVG or HTML file gets no scripts and no access to the API.
    let no_scripts = HeaderValue::from_static(
        "sandbox; default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
    );
    let files = Router::new()
        .nest_service("/jobs", ServeDir::new(app.config.jobs_dir()))
        .layer(SetResponseHeaderLayer::overriding(CONTENT_SECURITY_POLICY, no_scripts))
        .layer(SetResponseHeaderLayer::overriding(
            X_CONTENT_TYPE_OPTIONS,
            HeaderValue::from_static("nosniff"),
        ));

    // Everything under /api needs a session when the gate is on, except the routes that give one.
    let api = Router::new()
        .route(
            "/api/v1/openapi.json",
            get(|| async { ([("content-type", "application/json")], openapi_json()) }),
        )
        .route("/api/v1/system", get(system))
        .merge(management::routes())
        .merge(crate::hugging_face::routes())
        .merge(crate::engines::routes())
        .route("/api/v1/tasks", get(tasks))
        .route("/api/v1/jobs", get(list_jobs).post(create_job))
        .route("/api/v1/jobs/{id}", get(get_job).delete(delete_job))
        .route("/api/v1/creations", get(list_creations))
        .route("/api/v1/creations/{id}", get(get_creation))
        .route("/api/v1/jobs/{id}/cancel", post(cancel_job))
        .route(
            "/api/v1/imports/image",
            post(import_image).layer(DefaultBodyLimit::max(MAX_PICTURE_BYTES)),
        )
        .route(
            "/api/v1/imports/prototype",
            get(crate::prototype::status).post(crate::prototype::import),
        )
        .route("/api/v1/events", get(events))
        .nest("/api/v1/files", files)
        // Anything else under /api is a mistake, not a page of the interface.
        .route(
            "/api/{*rest}",
            any(|| async {
                Failure::new(StatusCode::NOT_FOUND, ErrorCode::NotFound, "no such endpoint")
            }),
        )
        .route_layer(from_fn_with_state(app.clone(), access::require_session))
        .merge(access::routes())
        // Outside the session check: a write sent by another site is refused, gate on or off.
        .route_layer(from_fn(access::refuse_other_sites))
        // Outermost: with the gate open, a host name that is not this machine's gets nothing.
        .route_layer(from_fn_with_state(app.clone(), access::refuse_foreign_hosts));

    // The interface and the health check hold nothing private: the gate screen needs them.
    let router = Router::new().route("/healthz", get(|| async { "ok" })).merge(api);

    let router = match &app.config.ui_dir {
        // The interface is a single-page application: unknown paths get its entry page.
        Some(ui) => router
            .fallback_service(ServeDir::new(ui).fallback(ServeFile::new(ui.join("index.html")))),
        None => router,
    };
    with_security_headers(router.with_state(app)).layer(TraceLayer::new_for_http())
}

/// The headers that tell a browser how to treat every answer, the interface's pages included.
fn with_security_headers(router: Router) -> Router {
    router
        // `if_not_present`: the job files have set their sandbox policy already.
        .layer(SetResponseHeaderLayer::if_not_present(
            CONTENT_SECURITY_POLICY,
            HeaderValue::from_static(PAGE_POLICY),
        ))
        // The same rule as `frame-ancestors`, for browsers that predate it.
        .layer(SetResponseHeaderLayer::overriding(
            X_FRAME_OPTIONS,
            HeaderValue::from_static("DENY"),
        ))
        .layer(SetResponseHeaderLayer::overriding(
            X_CONTENT_TYPE_OPTIONS,
            HeaderValue::from_static("nosniff"),
        ))
        // Not `no-referrer`: under it a browser sends `Origin: null` with a write to the same
        // site, which `access::refuse_other_sites` would then refuse.
        .layer(SetResponseHeaderLayer::overriding(
            REFERRER_POLICY,
            HeaderValue::from_static("same-origin"),
        ))
}

/// Version, mode and workers.
#[utoipa::path(get, path = "/api/v1/system", tag = "system", responses((status = 200, body = SystemInfo)))]
async fn system(State(app): State<Arc<App>>) -> Json<SystemInfo> {
    Json(management::system_info(&app))
}

/// Every task a job can be created for.
#[utoipa::path(get, path = "/api/v1/tasks", tag = "system", responses((status = 200, body = TaskList)))]
async fn tasks(State(app): State<Arc<App>>) -> Json<TaskList> {
    Json(TaskList { tasks: app.registry.tasks() })
}

#[derive(Debug, Deserialize, IntoParams)]
#[into_params(parameter_in = Query)]
struct ListQuery {
    /// How many jobs to return, 100 by default and 500 at most.
    limit: Option<u32>,
}

/// The latest jobs, most recent first.
#[utoipa::path(get, path = "/api/v1/jobs", tag = "jobs", params(ListQuery), responses((status = 200, body = JobList)))]
async fn list_jobs(
    State(app): State<Arc<App>>,
    Query(query): Query<ListQuery>,
) -> Result<Json<JobList>, Failure> {
    let limit = query.limit.unwrap_or(DEFAULT_LIST_LIMIT).min(MAX_LIST_LIMIT);
    Ok(Json(JobList { jobs: app.store.recent(limit)? }))
}

/// Queues a job. It starts when its worker and the GPU are free.
#[utoipa::path(
    post, path = "/api/v1/jobs", tag = "jobs", request_body = CreateJob,
    responses((status = 201, body = Job), (status = 400, body = ApiError, description = "Unknown task or malformed parameters"))
)]
async fn create_job(
    State(app): State<Arc<App>>,
    Json(request): Json<CreateJob>,
) -> Result<(StatusCode, Json<Job>), Failure> {
    let Some(offer) = app.registry.find_task(&request.task) else {
        let message = format!("no reachable worker offers the task {:?}", request.task);
        return Err(Failure::new(StatusCode::BAD_REQUEST, ErrorCode::InvalidParams, message));
    };
    if !request.params.is_object() {
        return Err(Failure::new(
            StatusCode::BAD_REQUEST,
            ErrorCode::InvalidParams,
            "params must be an object",
        ));
    }
    select_model(&offer.task, model_param(&offer.task, &request.params)).map_err(|error| {
        Failure::new(StatusCode::BAD_REQUEST, ErrorCode::InvalidParams, error.to_string())
    })?;
    check_plan(&request.then).map_err(|error| {
        Failure::new(StatusCode::BAD_REQUEST, ErrorCode::InvalidParams, error.to_string())
    })?;
    // A step whose task nobody offers would only fail later, when the user has stopped looking.
    if let Some(step) = all_steps(&request.then)
        .into_iter()
        .find(|step| app.registry.find_task(&step.task).is_none())
    {
        let message = format!("no reachable worker offers the task {:?}", step.task);
        return Err(Failure::new(StatusCode::BAD_REQUEST, ErrorCode::InvalidParams, message));
    }
    if let Some(id) = &request.attach_to
        && app.store.get(id)?.is_none()
    {
        let message = format!("no job {id:?} to attach the new job to");
        return Err(Failure::new(StatusCode::BAD_REQUEST, ErrorCode::InvalidParams, message));
    }
    let job = chain::new_job(request.task, request.params, request.then, offer.worker);
    // A job given a file of another job joins the creation of that job: the store links it.
    let attach_to = request.attach_to.as_deref();
    let job =
        app.store.insert_linked(job, offer.task.lane, offer.task.starts_creation, attach_to)?;
    app.announce(Event::Job { job: Box::new(job.clone()) });
    app.wake.notify_one();
    Ok((StatusCode::CREATED, Json(job)))
}

#[utoipa::path(
    get, path = "/api/v1/jobs/{id}", tag = "jobs", params(("id" = String, Path, description = "Job identifier")),
    responses((status = 200, body = Job), (status = 404, body = ApiError))
)]
async fn get_job(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
) -> Result<Json<Job>, Failure> {
    Ok(Json(find(&app, &id)?))
}

/// Deletes a job, every job made from it, and their files. Deleting the first job of a
/// creation deletes the creation.
///
/// Refused while one of those jobs is queued or running, or while a job that reads one of their
/// files is (an edit of a picture, for example): cancel it first, or let it end.
#[utoipa::path(
    delete, path = "/api/v1/jobs/{id}", tag = "jobs", params(("id" = String, Path, description = "Job identifier")),
    responses(
        (status = 200, body = Deleted),
        (status = 404, body = ApiError),
        (status = 409, body = ApiError, description = "A job of the line, or a job that reads one of its files, is queued or running")
    )
)]
async fn delete_job(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
) -> Result<Json<Deleted>, Failure> {
    // The records go first, in one step of the store: a folder that could not be removed is only
    // lost space, while a record without its files would be a result that cannot be opened.
    // It never falls between the end of a job and the creation of the steps that follow it,
    // which read its files (see `App::handoff`).
    let deletion = {
        let _handoff = app.handoff();
        app.store.delete_line(&id)?
    };
    let jobs = match deletion {
        LineDeletion::Deleted(jobs) => jobs,
        LineDeletion::Missing => {
            return Err(Failure::new(StatusCode::NOT_FOUND, ErrorCode::NotFound, "no such job"));
        }
        LineDeletion::AtWork => {
            return Err(Failure::new(
                StatusCode::CONFLICT,
                ErrorCode::Conflict,
                "this job, one made from it, or one that reads its files is queued or running: \
                 cancel it first, or let it end",
            ));
        }
    };
    for job in &jobs {
        let folder = app.config.jobs_dir().join(job);
        match tokio::fs::remove_dir_all(&folder).await {
            Ok(()) => {}
            // A job that failed before writing anything has no folder.
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
            Err(error) => {
                tracing::warn!(%error, folder = %folder.display(), "could not remove the files of a deleted job");
            }
        }
    }
    app.announce(Event::Deleted { jobs: jobs.clone() });
    Ok(Json(Deleted { jobs }))
}

#[derive(Debug, Deserialize, IntoParams)]
#[into_params(parameter_in = Query)]
struct CreationsQuery {
    /// Only the creations whose prompt or file name contains this text.
    search: Option<String>,
    /// Only the creations whose picture was generated, or was brought by the user.
    picture: Option<PictureOrigin>,
    /// Only the creations with a finished 3D model, or without any.
    models: Option<ModelFilter>,
    /// Only the creations drawn from a file of this job (an edit, a piece of a character).
    source: Option<String>,
    /// The order of the list, `updated` by default.
    sort: Option<CreationOrder>,
    /// How many creations to return, 100 by default and 500 at most.
    limit: Option<u32>,
    /// How many creations to pass over first: the next page of a long library.
    offset: Option<u32>,
}

/// The library: every picture with what was made from it, most recently updated first unless
/// `sort` says otherwise. The filters add up.
///
/// A first job that failed or was cancelled gave no picture and is not listed: it stays in the
/// list of jobs.
#[utoipa::path(get, path = "/api/v1/creations", tag = "library", params(CreationsQuery), responses((status = 200, body = CreationList)))]
async fn list_creations(
    State(app): State<Arc<App>>,
    Query(query): Query<CreationsQuery>,
) -> Result<Json<CreationList>, Failure> {
    let wanted = LibraryQuery {
        search: query.search.as_deref().map(str::trim).filter(|text| !text.is_empty()),
        picture: query.picture,
        models: query.models,
        source: query.source.as_deref(),
        order: query.sort.unwrap_or_default(),
        limit: query.limit.unwrap_or(DEFAULT_LIST_LIMIT).min(MAX_LIST_LIMIT),
        offset: query.offset.unwrap_or(0),
    };
    let (creations, total) = app.store.creations(&wanted)?;
    Ok(Json(CreationList { creations, total }))
}

/// One creation, by the identifier of its first job.
#[utoipa::path(
    get, path = "/api/v1/creations/{id}", tag = "library", params(("id" = String, Path, description = "Identifier of the creation: the one of its first job")),
    responses((status = 200, body = Creation), (status = 404, body = ApiError))
)]
async fn get_creation(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
) -> Result<Json<Creation>, Failure> {
    app.store
        .creation(&id)?
        .map(Json)
        .ok_or_else(|| Failure::new(StatusCode::NOT_FOUND, ErrorCode::NotFound, "no such creation"))
}

/// Cancels a job. A queued job is cancelled at once; a running one at its worker's next
/// checkpoint, so the answer may still say `running`. A job last seen `queued` may turn out to
/// have been taken by its worker already: it is then cancelled as a running one.
#[utoipa::path(
    post, path = "/api/v1/jobs/{id}/cancel", tag = "jobs", params(("id" = String, Path, description = "Job identifier")),
    responses(
        (status = 200, body = Job),
        (status = 404, body = ApiError),
        (status = 409, body = ApiError, description = "The job has already ended"),
        (status = 502, body = ApiError, description = "The worker running the job could not be told, or the worker of a queued job may already run it and does not answer")
    )
)]
async fn cancel_job(
    State(app): State<Arc<App>>,
    Path(id): Path<String>,
) -> Result<Json<Job>, Failure> {
    let _turn = app.turn.lock().await;
    let mut job = find(&app, &id)?;
    // A queued job may already run at its worker, when the answer to its run came too late.
    if !engine::settle_unanswered_run(&app, &mut job).await? {
        return Err(Failure::new(
            StatusCode::BAD_GATEWAY,
            ErrorCode::WorkerUnavailable,
            "the worker may already run this job and does not answer: try again",
        ));
    }
    match job.state {
        JobState::Queued => engine::finish(&app, &mut job, JobEvent::Cancel, None)?,
        JobState::Running => {
            let worker = app.registry.entry(&job.worker);
            let url = worker.map(|entry| entry.url).unwrap_or_default();
            if let Err(error) = app.client.cancel(&url).await {
                return Err(Failure { status: StatusCode::BAD_GATEWAY, error: error.info() });
            }
            app.wake.notify_one();
        }
        _ => {
            return Err(Failure::new(
                StatusCode::CONFLICT,
                ErrorCode::Conflict,
                "the job has already ended",
            ));
        }
    }
    Ok(Json(job))
}

#[derive(Debug, Deserialize, IntoParams)]
#[into_params(parameter_in = Query)]
struct ImportQuery {
    /// The name the file had on the user's machine. Kept as a fact, shown in the interface.
    name: Option<String>,
}

/// Brings a picture in: the body is the file itself, PNG, JPEG or WebP.
///
/// The answer is a job of the task `image.import` that has already succeeded, with the picture
/// as its `image` artefact: it can be given to `shape.generate` like a generated one.
#[utoipa::path(
    post, path = "/api/v1/imports/image", tag = "jobs", params(ImportQuery),
    request_body(content = Vec<u8>, content_type = "application/octet-stream", description = "The picture file, 64 MB at most"),
    responses(
        (status = 201, body = Job),
        (status = 400, body = ApiError, description = "Not a PNG, JPEG or WebP file"),
        (status = 413, body = ApiError, description = "Larger than 64 MB")
    )
)]
async fn import_image(
    State(app): State<Arc<App>>,
    Query(query): Query<ImportQuery>,
    body: Result<Bytes, BytesRejection>,
) -> Result<(StatusCode, Json<Job>), Failure> {
    let bytes = body.map_err(|rejection| {
        // The only rejection a client can cause is a body over the limit.
        let megabytes = MAX_PICTURE_BYTES / (1024 * 1024);
        let message =
            format!("the picture cannot be read ({rejection}); the limit is {megabytes} MB");
        Failure::new(StatusCode::PAYLOAD_TOO_LARGE, ErrorCode::InvalidParams, message)
    })?;
    let Some(format) = picture::recognise(&bytes) else {
        return Err(Failure::new(
            StatusCode::BAD_REQUEST,
            ErrorCode::InvalidParams,
            "the file is not a PNG, JPEG or WebP picture",
        ));
    };

    // The file is named by the control plane, from what it recognised: the name and the type
    // announced by the client decide nothing.
    let id = uuid::Uuid::now_v7().simple().to_string();
    let file_name = format!("image.{}", format.extension());
    let folder = app.config.jobs_dir().join(&id);
    let stored = async {
        tokio::fs::create_dir_all(&folder).await?;
        tokio::fs::write(folder.join(&file_name), &bytes).await
    };
    if let Err(error) = stored.await {
        tracing::error!(%error, folder = %folder.display(), "could not store an imported picture");
        return Err(Failure::new(
            StatusCode::INTERNAL_SERVER_ERROR,
            ErrorCode::Internal,
            "internal error, see the server log",
        ));
    }

    let mut params = serde_json::Map::new();
    if let Some(name) = query.name.as_deref().map(str::trim).filter(|name| !name.is_empty()) {
        let kept: String = name.chars().take(MAX_FILE_NAME_CHARS).collect();
        params.insert("file_name".into(), kept.into());
    }
    let now = TimestampMs::now();
    let job = Job {
        id: id.clone(),
        task: IMPORT_IMAGE_TASK.into(),
        params: params.into(),
        state: JobState::Succeeded,
        worker: CONTROL_PLANE.into(),
        progress: None,
        result: Some(TaskResult {
            artefacts: vec![Artefact {
                role: "image".into(),
                path: format!("{JOBS_DIR}/{id}/{file_name}"),
                media_type: format.media_type().into(),
                bytes: bytes.len() as u64,
            }],
            metadata: serde_json::Map::new(),
            measure: None,
        }),
        error: None,
        created_at: now,
        started_at: Some(now),
        ended_at: Some(now),
        parent: None,
        creation: id.clone(),
        source: None,
        then: Vec::new(),
    };
    // The lane only orders jobs that wait, and this one never does.
    app.store.insert(&job, Lane::Cpu)?;
    app.announce(Event::Job { job: Box::new(job.clone()) });
    Ok((StatusCode::CREATED, Json(job)))
}

/// Live updates as server-sent events.
///
/// Each event is named after its `type` (`job`, `workers`) and carries an `Event` as JSON. The
/// stream opens with the current state of the workers. A client that reconnects must fetch the
/// job list again: events sent while it was away are not replayed. When the gate is on, the
/// stream ends with the session that opened it: on leaving, on expiry, or when a newer session
/// pushes it out.
#[utoipa::path(
    get, path = "/api/v1/events", tag = "system",
    responses((status = 200, content_type = "text/event-stream", body = Event))
)]
async fn events(
    State(app): State<Arc<App>>,
    headers: HeaderMap,
) -> Sse<impl Stream<Item = Result<SseEvent, Infallible>>> {
    let session = access::StreamSession::of(Arc::clone(&app.access), &headers);
    let session_ended = session.ended();
    let first = Event::Workers { workers: app.registry.snapshot() };
    // A subscriber that falls too far behind gets an error from the channel: ending its stream
    // makes the browser reconnect and start again from a clean state.
    let live =
        BroadcastStream::new(app.subscribe()).take_while(|event| std::future::ready(event.is_ok()));
    let stream = stream::once(std::future::ready(first))
        .chain(live.filter_map(|event| std::future::ready(event.ok())))
        .take_while(move |_| std::future::ready(session.is_live()))
        .map(|event| Ok(server_sent(&event)))
        .take_until(app.stopped())
        .take_until(session_ended);
    Sse::new(stream).keep_alive(KeepAlive::default())
}

fn server_sent(event: &Event) -> SseEvent {
    let name = match event {
        Event::Job { .. } => "job",
        Event::Workers { .. } => "workers",
        Event::Deleted { .. } => "deleted",
        Event::Engines { .. } => "engines",
    };
    SseEvent::default().event(name).json_data(event).unwrap_or_default()
}

fn find(app: &App, id: &str) -> Result<Job, Failure> {
    app.store
        .get(id)?
        .ok_or_else(|| Failure::new(StatusCode::NOT_FOUND, ErrorCode::NotFound, "no such job"))
}

/// An error answer: an HTTP status and the protocol's error body.
pub struct Failure {
    status: StatusCode,
    error: ErrorInfo,
}

impl Failure {
    pub(crate) fn new(status: StatusCode, code: ErrorCode, message: impl Into<String>) -> Self {
        Self { status, error: ErrorInfo::new(code, message) }
    }
}

impl IntoResponse for Failure {
    fn into_response(self) -> Response {
        (self.status, Json(ApiError { error: self.error })).into_response()
    }
}

impl From<StoreError> for Failure {
    fn from(error: StoreError) -> Self {
        // The details go to the log; clients only learn that it is not their fault.
        tracing::error!(%error, "a request failed on the store");
        Self::new(
            StatusCode::INTERNAL_SERVER_ERROR,
            ErrorCode::Internal,
            "internal error, see the server log",
        )
    }
}
