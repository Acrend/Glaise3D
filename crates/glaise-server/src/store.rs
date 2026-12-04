//! Jobs in SQLite.
//!
//! One file, `glaise.db`, in the data directory. Metadata only: the files a job produces stay
//! plain files beside it. Structured fields (parameters, progress, result, error) are stored as
//! JSON text, since they are only ever read back whole.
//!
//! Queries are short and the queue is small, so calls are made directly from async code behind a
//! mutex instead of going through a thread pool: simpler to read, and never slow enough to matter.

use std::path::Path;
use std::sync::{Mutex, MutexGuard};

use glaise_protocol::api::{Job, JobState};
use glaise_protocol::common::{Lane, TimestampMs};
use rusqlite::types::Type;
use rusqlite::{Connection, OptionalExtension, Row, params};
use serde::Serialize;
use serde::de::DeserializeOwned;

/// Schema changes, in order. Never edit an entry that has shipped: append a new one.
const MIGRATIONS: &[&str] = &["
    CREATE TABLE jobs (
        id          TEXT PRIMARY KEY,
        task        TEXT NOT NULL,
        worker      TEXT NOT NULL,
        lane        TEXT NOT NULL,
        params      TEXT NOT NULL,
        state       TEXT NOT NULL,
        progress    TEXT,
        result      TEXT,
        error       TEXT,
        created_at  INTEGER NOT NULL,
        started_at  INTEGER,
        ended_at    INTEGER
    );
    CREATE INDEX jobs_by_state ON jobs (state);
    CREATE INDEX jobs_by_creation ON jobs (created_at);
"];

const COLUMNS: &str = "id, task, worker, lane, params, state, progress, result, error, \
                       created_at, started_at, ended_at";

#[derive(Debug, thiserror::Error)]
pub enum StoreError {
    #[error("database error: {0}")]
    Database(#[from] rusqlite::Error),
    #[error("could not encode a job for storage: {0}")]
    Encoding(#[from] serde_json::Error),
}

pub type Result<T> = std::result::Result<T, StoreError>;

pub struct Store {
    connection: Mutex<Connection>,
}

impl Store {
    pub fn open(path: &Path) -> Result<Self> {
        let connection = Connection::open(path)?;
        // Write-ahead logging keeps the file consistent if the process is killed mid-write.
        connection.pragma_update(None, "journal_mode", "WAL")?;
        Self::prepare(connection)
    }

    /// A database that lives and dies with the process, for tests.
    pub fn in_memory() -> Result<Self> {
        Self::prepare(Connection::open_in_memory()?)
    }

    fn prepare(mut connection: Connection) -> Result<Self> {
        // SQLite keeps one free integer per file, `user_version`: here, the number of migrations applied.
        let applied: u32 = connection.pragma_query_value(None, "user_version", |row| row.get(0))?;
        for (version, migration) in (1u32..).zip(MIGRATIONS).skip(applied as usize) {
            let transaction = connection.transaction()?;
            transaction.execute_batch(migration)?;
            transaction.pragma_update(None, "user_version", version)?;
            transaction.commit()?;
        }
        Ok(Self { connection: Mutex::new(connection) })
    }

    fn connection(&self) -> MutexGuard<'_, Connection> {
        // A panic while holding the lock cannot leave SQLite half-written: keep going.
        self.connection.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    pub fn insert(&self, job: &Job, lane: Lane) -> Result<()> {
        self.connection().execute(
            &format!("INSERT INTO jobs ({COLUMNS}) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12)"),
            params![
                job.id,
                job.task,
                job.worker,
                keyword(&lane)?,
                serde_json::to_string(&job.params)?,
                keyword(&job.state)?,
                optional_json(&job.progress)?,
                optional_json(&job.result)?,
                optional_json(&job.error)?,
                job.created_at.0,
                job.started_at.map(|at| at.0),
                job.ended_at.map(|at| at.0),
            ],
        )?;
        Ok(())
    }

    /// Writes back everything that can change after creation.
    pub fn save(&self, job: &Job) -> Result<()> {
        self.connection().execute(
            "UPDATE jobs SET state = ?2, progress = ?3, result = ?4, error = ?5, started_at = ?6, ended_at = ?7
             WHERE id = ?1",
            params![
                job.id,
                keyword(&job.state)?,
                optional_json(&job.progress)?,
                optional_json(&job.result)?,
                optional_json(&job.error)?,
                job.started_at.map(|at| at.0),
                job.ended_at.map(|at| at.0),
            ],
        )?;
        Ok(())
    }

    pub fn get(&self, id: &str) -> Result<Option<Job>> {
        let found = self
            .connection()
            .query_row(&format!("SELECT {COLUMNS} FROM jobs WHERE id = ?1"), [id], read_job)
            .optional()?;
        Ok(found.map(|(job, _lane)| job))
    }

    /// The latest jobs, most recent first.
    pub fn recent(&self, limit: u32) -> Result<Vec<Job>> {
        let rows = self.select("ORDER BY created_at DESC, rowid DESC LIMIT ?1", [limit])?;
        Ok(rows.into_iter().map(|(job, _lane)| job).collect())
    }

    /// Jobs that are waiting or running, oldest first: the queue.
    pub fn active(&self) -> Result<Vec<(Job, Lane)>> {
        let (queued, running) = (keyword(&JobState::Queued)?, keyword(&JobState::Running)?);
        self.select("WHERE state IN (?1, ?2) ORDER BY created_at, rowid", [queued, running])
    }

    fn select(&self, clause: &str, values: impl rusqlite::Params) -> Result<Vec<(Job, Lane)>> {
        let connection = self.connection();
        let mut statement = connection.prepare(&format!("SELECT {COLUMNS} FROM jobs {clause}"))?;
        let rows = statement.query_map(values, read_job)?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }
}

/// Reads one row, in the order of [`COLUMNS`].
fn read_job(row: &Row<'_>) -> rusqlite::Result<(Job, Lane)> {
    let job = Job {
        id: row.get(0)?,
        task: row.get(1)?,
        worker: row.get(2)?,
        params: decode(4, serde_json::from_str(&row.get::<_, String>(4)?))?,
        state: decode(5, from_keyword(&row.get::<_, String>(5)?))?,
        progress: read_optional_json(row, 6)?,
        result: read_optional_json(row, 7)?,
        error: read_optional_json(row, 8)?,
        created_at: TimestampMs(row.get(9)?),
        started_at: row.get::<_, Option<i64>>(10)?.map(TimestampMs),
        ended_at: row.get::<_, Option<i64>>(11)?.map(TimestampMs),
    };
    let lane = decode(3, from_keyword(&row.get::<_, String>(3)?))?;
    Ok((job, lane))
}

fn read_optional_json<T: DeserializeOwned>(
    row: &Row<'_>,
    column: usize,
) -> rusqlite::Result<Option<T>> {
    match row.get::<_, Option<String>>(column)? {
        Some(text) => decode(column, serde_json::from_str(&text)).map(Some),
        None => Ok(None),
    }
}

fn decode<T>(column: usize, parsed: serde_json::Result<T>) -> rusqlite::Result<T> {
    parsed.map_err(|error| {
        rusqlite::Error::FromSqlConversionFailure(column, Type::Text, Box::new(error))
    })
}

fn optional_json<T: Serialize>(value: &Option<T>) -> serde_json::Result<Option<String>> {
    value.as_ref().map(serde_json::to_string).transpose()
}

/// An enum of the protocol as the bare word it is written with in JSON (`queued`, `gpu`), so
/// that the database can be read and queried by hand.
fn keyword<T: Serialize>(value: &T) -> serde_json::Result<String> {
    match serde_json::to_value(value)? {
        serde_json::Value::String(word) => Ok(word),
        other => Ok(other.to_string()),
    }
}

fn from_keyword<T: DeserializeOwned>(word: &str) -> serde_json::Result<T> {
    serde_json::from_value(serde_json::Value::String(word.to_string()))
}

#[cfg(test)]
mod tests {
    use glaise_protocol::common::{ErrorCode, ErrorInfo, Progress};
    use serde_json::json;

    use super::*;

    fn job(id: &str, created_at: i64) -> Job {
        Job {
            id: id.to_string(),
            task: "image.generate".to_string(),
            params: json!({ "prompt": "a blue teapot" }),
            state: JobState::Queued,
            worker: "image".to_string(),
            progress: None,
            result: None,
            error: None,
            created_at: TimestampMs(created_at),
            started_at: None,
            ended_at: None,
        }
    }

    #[test]
    fn a_job_comes_back_as_it_was_stored() {
        let store = Store::in_memory().unwrap();
        let mut stored = job("a", 10);
        store.insert(&stored, Lane::Gpu).unwrap();
        assert_eq!(store.get("a").unwrap(), Some(stored.clone()));
        assert_eq!(store.get("missing").unwrap(), None);

        stored.state = JobState::Failed;
        stored.progress =
            Some(Progress { stage: "sampling".into(), fraction: 0.5, ..Progress::default() });
        stored.error = Some(ErrorInfo::new(ErrorCode::OutOfMemory, "out of VRAM"));
        stored.started_at = Some(TimestampMs(20));
        stored.ended_at = Some(TimestampMs(30));
        store.save(&stored).unwrap();
        assert_eq!(store.get("a").unwrap(), Some(stored));
    }

    #[test]
    fn the_queue_is_oldest_first_and_holds_only_unfinished_jobs() {
        let store = Store::in_memory().unwrap();
        for (id, created_at) in [("late", 30), ("early", 10), ("done", 20)] {
            store.insert(&job(id, created_at), Lane::Gpu).unwrap();
        }
        let mut done = job("done", 20);
        done.state = JobState::Succeeded;
        store.save(&done).unwrap();

        let queue: Vec<String> =
            store.active().unwrap().into_iter().map(|(job, _)| job.id).collect();
        assert_eq!(queue, ["early", "late"]);
        let recent: Vec<String> = store.recent(2).unwrap().into_iter().map(|job| job.id).collect();
        assert_eq!(recent, ["late", "done"]);
    }

    #[test]
    fn the_schema_is_applied_once() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("glaise.db");
        Store::open(&path).unwrap().insert(&job("a", 1), Lane::Cpu).unwrap();
        let reopened = Store::open(&path).unwrap();
        assert_eq!(reopened.active().unwrap().len(), 1);
        assert_eq!(reopened.active().unwrap()[0].1, Lane::Cpu);
    }
}
