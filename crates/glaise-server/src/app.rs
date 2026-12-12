//! Shared state of the control plane, and start-up.

use std::collections::HashSet;
use std::future::Future;
use std::net::SocketAddr;
use std::sync::Arc;
use std::time::Duration;

use anyhow::Context;
use glaise_protocol::api::{Event, Job};
use tokio::net::TcpListener;
use tokio::sync::{Mutex, Notify, broadcast, watch};

use crate::access::Access;
use crate::config::ServeConfig;
use crate::hugging_face::TokenStore;
use crate::library_lock::LibraryLock;
use crate::memory::Memory;
use crate::store::{self, Store};
use crate::workers::{Registry, WorkerClient};
use crate::{api, engine};

/// A request to a worker that takes longer than this counts as no answer. Every operation of the
/// protocol answers at once: long work is a job followed through `status`.
const WORKER_TIMEOUT: Duration = Duration::from_secs(5);

/// Events kept for a slow subscriber before it is dropped and has to reconnect.
const EVENT_BACKLOG: usize = 256;

/// How long the requests under way are waited for once a stop is asked. Whoever started the
/// control plane gives it ten seconds before killing it (`docker stop`, the desktop
/// application), and nobody does when that program is gone: the control plane must end by
/// itself, and before that.
const STOP_PATIENCE: Duration = Duration::from_secs(5);

pub struct App {
    pub config: ServeConfig,
    pub store: Store,
    pub registry: Registry,
    pub client: WorkerClient,
    pub(crate) memory: std::sync::Mutex<Memory>,
    events: broadcast::Sender<Event>,
    /// Wakes the engine before its next poll: a job arrived, or a cancellation was asked.
    pub wake: Notify,
    /// Held by whoever changes jobs, so that the engine and a request handler never decide the
    /// fate of the same job at the same time.
    pub turn: Mutex<()>,
    /// Held while a job that ended is recorded and the jobs that follow it are created, and while
    /// a line is deleted: a deletion between the two would take the files the followers read.
    /// Only the store is used under it, never a worker, so a deletion never waits for one.
    handoff: std::sync::Mutex<()>,
    /// The workers that were asked to park or unload their model and have not answered yet.
    pub moving_models: InFlight,
    /// The access gate: whether a token is required, the sessions it gave.
    pub access: Arc<Access>,
    /// The Hugging Face token entered in the interface.
    pub hugging_face: TokenStore,
    /// Held by an import of the prototype library from the moment it reads what is already
    /// here until it has stored what it copied: two at once would both import the same items.
    /// An async lock, so that a request waiting for it holds no thread of the server.
    pub(crate) importing: Arc<Mutex<()>>,
    /// The engines of the workers, when this control plane starts them from engines of this
    /// machine (`--launch local`). Set once, after the launcher has started.
    pub engines: std::sync::OnceLock<crate::engines::EngineManager>,
    stopping: watch::Sender<bool>,
    /// Held for as long as this control plane exists: no other one runs on the same library.
    _library: LibraryLock,
}

/// Names of things that are being done right now, so that nobody starts them a second time.
#[derive(Default)]
pub struct InFlight(std::sync::Mutex<HashSet<String>>);

impl InFlight {
    /// Marks `name` as started. False when it already was: the caller must not start it again.
    pub fn begin(&self, name: &str) -> bool {
        self.names().insert(name.to_owned())
    }

    pub fn contains(&self, name: &str) -> bool {
        self.names().contains(name)
    }

    pub fn end(&self, name: &str) {
        self.names().remove(name);
    }

    fn names(&self) -> std::sync::MutexGuard<'_, HashSet<String>> {
        self.0.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }
}

impl App {
    /// Prepares the control plane. Refuses, with the reason, when the access settings would make
    /// it reachable from another machine without a token.
    pub fn new(config: ServeConfig) -> anyhow::Result<Arc<Self>> {
        // Not told where it is published, the control plane takes the address it listens on:
        // in a container that is every address, so a plain `docker run -p` without a token
        // stops here instead of opening the library to the network.
        let published =
            config.published_address.clone().unwrap_or_else(|| config.listen.ip().to_string());
        let gate = glaise_core::access::gate(config.access_token.as_deref(), Some(&published))
            .context("the access settings are not safe")?;
        let jobs_dir = config.jobs_dir();
        std::fs::create_dir_all(&jobs_dir)
            .with_context(|| format!("cannot create the data directory {}", jobs_dir.display()))?;
        // Before the database is opened: a second control plane must not even upgrade it.
        let library = LibraryLock::take(&config.data_dir)?;
        let database = config.database_path();
        let store = Store::open(&database)
            .with_context(|| format!("cannot open the database {}", database.display()))?;
        Ok(Arc::new(Self {
            memory: Memory::new(store.chosen_budget()?.map(Into::into), config.budget()),
            registry: Registry::new(&config.workers),
            client: WorkerClient::new(WORKER_TIMEOUT)?,
            events: broadcast::channel(EVENT_BACKLOG).0,
            wake: Notify::new(),
            turn: Mutex::new(()),
            handoff: std::sync::Mutex::default(),
            moving_models: InFlight::default(),
            access: Arc::new(Access::new(gate, config.allowed_hosts.clone())),
            hugging_face: TokenStore::new(&config.data_dir, config.hugging_face_token.as_ref()),
            importing: Arc::default(),
            engines: std::sync::OnceLock::new(),
            stopping: watch::channel(false).0,
            _library: library,
            store,
            config,
        }))
    }

    pub(crate) fn handoff(&self) -> std::sync::MutexGuard<'_, ()> {
        self.handoff.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    pub(crate) fn memory(&self) -> std::sync::MutexGuard<'_, Memory> {
        self.memory.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    /// Sends an event to every connected client. Nobody listening is not an error.
    pub fn announce(&self, event: Event) {
        let _ = self.events.send(event);
    }

    pub fn subscribe(&self) -> broadcast::Receiver<Event> {
        self.events.subscribe()
    }

    /// Saves a job that changed and tells the clients.
    pub fn record(&self, job: &Job) -> store::Result<()> {
        self.store.save(job)?;
        self.announce(Event::Job { job: Box::new(job.clone()) });
        Ok(())
    }

    /// Completes when the server starts shutting down. Event streams end on it: they would
    /// otherwise keep their connection, and so the server, open for ever.
    pub fn stopped(&self) -> impl Future<Output = ()> + Send + 'static + use<> {
        let mut stopping = self.stopping.subscribe();
        async move {
            let _ = stopping.wait_for(|stopping| *stopping).await;
        }
    }
}

/// Serves the API on `listener` and runs the engine until `shutdown` completes, then lets the
/// requests under way end, for [`STOP_PATIENCE`] at most: a request that never ends (an upload
/// whose sender went silent) is not waited for any longer, so that a stop always stops. Such a
/// request is not cut here: it ends with the process, which `glaise serve` ends once its
/// workers have stopped too.
///
/// Handlers may ask for the address of the connection: the access gate counts wrong tokens by it.
pub async fn serve(
    app: Arc<App>,
    listener: TcpListener,
    shutdown: impl Future<Output = ()> + Send + 'static,
) -> anyhow::Result<()> {
    serve_with_patience(app, listener, shutdown, STOP_PATIENCE).await
}

async fn serve_with_patience(
    app: Arc<App>,
    listener: TcpListener,
    shutdown: impl Future<Output = ()> + Send + 'static,
    patience: Duration,
) -> anyhow::Result<()> {
    let engine = tokio::spawn(engine::run(app.clone()));
    let router = api::router(app.clone());
    let service = router.into_make_service_with_connect_info::<SocketAddr>();
    let (say_stop_asked, stop_asked) = tokio::sync::oneshot::channel::<()>();
    let serving = axum::serve(listener, service).with_graceful_shutdown(async move {
        shutdown.await;
        let _ = app.stopping.send(true);
        let _ = say_stop_asked.send(());
    });
    let out_of_patience = async move {
        // Never, when the server ends without having been asked to stop.
        if stop_asked.await.is_err() {
            std::future::pending::<()>().await;
        }
        tokio::time::sleep(patience).await;
    };
    let served = tokio::select! {
        served = serving => served,
        () = out_of_patience => {
            tracing::warn!(
                seconds = patience.as_secs(),
                "requests were still under way that long after the stop was asked: \
                 they are not waited for any longer"
            );
            Ok(())
        }
    };
    engine.abort();
    // Until the engine is gone it holds the application, and with it the library.
    let _ = engine.await;
    Ok(served?)
}
