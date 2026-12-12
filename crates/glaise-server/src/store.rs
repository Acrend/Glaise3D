//! Jobs in SQLite.
//!
//! One file, `glaise.db`, in the data directory. Metadata only: the files a job produces stay
//! plain files beside it. Structured fields (parameters, progress, result, error) are stored as
//! JSON text, since they are only ever read back whole.
//!
//! Queries are short and the queue is small, so calls are made directly from async code behind a
//! mutex instead of going through a thread pool: simpler to read, and never slow enough to matter.
//!
//! A job knows the job it was made from (`parent`) and the creation it belongs to (`creation`,
//! the first job of its line). The library is read from those two columns: a creation is the
//! set of jobs that share one.

use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::sync::{Mutex, MutexGuard};

use glaise_core::lineage::{self, Link, MadeFrom};
use glaise_protocol::api::{
    CONTROL_PLANE, Creation, CreationOrder, Job, JobState, MODEL_ROLE, ModelFilter, PictureOrigin,
};
use glaise_protocol::common::{Lane, MemoryNeed, TimestampMs};
use glaise_protocol::review::REVIEW_KEY;
use rusqlite::types::Type;
use rusqlite::{Connection, OptionalExtension, Row, params};
use serde::Serialize;
use serde::de::DeserializeOwned;

mod upgrade;

/// Schema changes, in order. Never edit an entry that has shipped: append a new one. Each entry
/// runs in one transaction and only goes forward (ADR 0028).
const MIGRATIONS: &[&str] = &[
    "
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
",
    "
    -- Lineage. Jobs stored before these columns existed are linked when the store opens.
    ALTER TABLE jobs ADD COLUMN parent TEXT;
    ALTER TABLE jobs ADD COLUMN creation TEXT;
    CREATE INDEX jobs_by_parent ON jobs (parent);
    CREATE INDEX jobs_of_creation ON jobs (creation);
",
    "
    -- The steps a job is followed by when it succeeds, as JSON. Absent: none.
    ALTER TABLE jobs ADD COLUMN then_steps TEXT;
",
    "
    CREATE TABLE settings (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
",
    "
    -- The job of another creation a job was made from (an edited picture, a piece). Absent: none.
    ALTER TABLE jobs ADD COLUMN source TEXT;
",
];

const COLUMNS: &str = "id, task, worker, lane, params, state, progress, result, error, \
                       created_at, started_at, ended_at, parent, creation, then_steps, source";

#[derive(Debug, thiserror::Error)]
pub enum StoreError {
    #[error("no job {0:?} to attach the new job to")]
    MissingAttachment(String),
    #[error("database error: {0}")]
    Database(#[from] rusqlite::Error),
    #[error("could not encode a value for storage: {0}")]
    Encoding(#[from] serde_json::Error),
    #[error(
        "this library was written by a newer version of Glaise3D (it is at step {found}, this \
         version knows {known}): install that version or restore a copy"
    )]
    Newer { found: u32, known: u32 },
    #[error(
        "could not copy the library to {path} before upgrading it: {reason}; \
         nothing was changed"
    )]
    Copy { path: PathBuf, reason: String },
}

pub type Result<T> = std::result::Result<T, StoreError>;

pub struct Store {
    connection: Mutex<Connection>,
}

impl Store {
    pub fn open(path: &Path) -> Result<Self> {
        let connection = Connection::open(path)?;
        // Before anything is written, even the journal mode: a newer library is left as it is,
        // and an older one is copied first.
        let applied = upgrade::applied_steps(&connection)?;
        let known = MIGRATIONS.len() as u32;
        upgrade::refuse_newer(applied, known)?;
        upgrade::copy_before_migrating(&connection, path, applied, known)?;
        // Write-ahead logging keeps the file consistent if the process is killed mid-write.
        connection.pragma_update(None, "journal_mode", "WAL")?;
        Self::prepare(connection)
    }

    /// A database that lives and dies with the process, for tests.
    pub fn in_memory() -> Result<Self> {
        Self::prepare(Connection::open_in_memory()?)
    }

    fn prepare(mut connection: Connection) -> Result<Self> {
        let applied = upgrade::applied_steps(&connection)?;
        for (version, migration) in (1u32..).zip(MIGRATIONS).skip(applied as usize) {
            let transaction = connection.transaction()?;
            transaction.execute_batch(migration)?;
            transaction.pragma_update(None, "user_version", version)?;
            transaction.commit()?;
        }
        let store = Self { connection: Mutex::new(connection) };
        store.link_unlinked_jobs()?;
        Ok(store)
    }

    pub fn chosen_budget(&self) -> Result<Option<MemoryNeed>> {
        let text: Option<String> = self
            .connection()
            .query_row("SELECT value FROM settings WHERE key = 'memory_budget'", [], |row| {
                row.get(0)
            })
            .optional()?;
        Ok(text.as_deref().map(serde_json::from_str).transpose()?)
    }

    pub fn choose_budget(&self, budget: Option<MemoryNeed>) -> Result<()> {
        let connection = self.connection();
        if let Some(budget) = budget {
            connection.execute(
                "INSERT INTO settings (key, value) VALUES ('memory_budget', ?1)
                 ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [serde_json::to_string(&budget)?],
            )?;
        } else {
            connection.execute("DELETE FROM settings WHERE key = 'memory_budget'", [])?;
        }
        Ok(())
    }

    /// Gives a parent and a creation to the jobs that were stored before lineage existed.
    /// Oldest first, so that a parent is always linked before the jobs made from it.
    fn link_unlinked_jobs(&self) -> Result<()> {
        let connection = self.connection();
        let unlinked =
            select(&connection, "WHERE creation IS NULL ORDER BY created_at, rowid", [])?;
        for (job, _lane) in unlinked {
            let parent = parent_of(&connection, &job.params)?;
            let creation = parent.as_ref().map_or(job.id.clone(), |parent| parent.creation.clone());
            connection.execute(
                "UPDATE jobs SET parent = ?2, creation = ?3 WHERE id = ?1",
                params![job.id, parent.map(|parent| parent.id), creation],
            )?;
        }
        Ok(())
    }

    /// The stored job whose file these parameters name, if any (see [`lineage`]).
    pub fn parent_of(&self, job_params: &serde_json::Value) -> Result<Option<Job>> {
        parent_of(&self.connection(), job_params)
    }

    fn connection(&self) -> MutexGuard<'_, Connection> {
        // A panic while holding the lock cannot leave SQLite half-written: keep going.
        self.connection.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    /// Stores a job as it is given, lineage included.
    pub fn insert(&self, job: &Job, lane: Lane) -> Result<()> {
        insert(&self.connection(), job, lane)
    }

    /// Stores a new job after linking it: if its parameters name a file of a stored job, that
    /// job becomes its parent and it joins the same creation, or, for a task that
    /// `starts_creation`, its source (see [`lineage::link`]). Returns the job as stored.
    ///
    /// Looking the parent up and inserting are one step, as deleting a line is one step (see
    /// [`Store::delete_line`]): a job can never be attached to a parent that is being deleted.
    ///
    /// A job given no file of a job joins the creation of `attach_to` when there is one: the
    /// garments of a character are drawn from a prompt, yet belong with the character.
    pub fn insert_linked(
        &self,
        mut job: Job,
        lane: Lane,
        starts_creation: bool,
        attach_to: Option<&str>,
    ) -> Result<Job> {
        let connection = self.connection();
        let attachment = attach_to
            .map(|id| {
                select(&connection, "WHERE id = ?1", [id])?
                    .into_iter()
                    .next()
                    .map(|(job, _lane)| job)
                    .ok_or_else(|| StoreError::MissingAttachment(id.to_owned()))
            })
            .transpose()?;
        let made_from = parent_of(&connection, &job.params)?.or(attachment);
        let made_from =
            made_from.as_ref().map(|from| MadeFrom { job: &from.id, creation: &from.creation });
        let Link { parent, creation, source } = lineage::link(&job.id, made_from, starts_creation);
        (job.parent, job.creation, job.source) = (parent, creation, source);
        insert(&connection, &job, lane)?;
        Ok(job)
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

    /// The library: the creations that have a picture or may still get one. A first job that
    /// failed or was cancelled left nothing to build on: it stays in the list of jobs and is
    /// not a creation to browse. See [`LibraryQuery`] for what narrows and orders the list.
    /// The creations a query lets through, `limit` of them from `offset` on, with how many
    /// there are in all.
    pub fn creations(&self, query: &LibraryQuery<'_>) -> Result<(Vec<Creation>, u32)> {
        let pattern = query.search.map(like_pattern);
        let alive = [JobState::Queued, JobState::Running, JobState::Succeeded];
        let [queued, running, succeeded] = alive.map(|state| keyword(&state));
        let brought = query.picture.map(|origin| origin == PictureOrigin::Brought);
        let with_model = query.models.map(|filter| filter == ModelFilter::With);
        // Every job of a creation is in its group: the oldest is where it started, the latest
        // is its last update.
        let latest_first = "MAX(created_at) DESC, MAX(rowid) DESC";
        let order = match query.order {
            CreationOrder::Updated => latest_first.to_string(),
            CreationOrder::Newest => "MIN(created_at) DESC, MIN(rowid) DESC".to_string(),
            CreationOrder::Oldest => "MIN(created_at), MIN(rowid)".to_string(),
            // The mark of a creation is the one its picture got last: a review of the picture
            // is a finished job made from the first job, with a review in its result. The
            // order is asked for by a person; nothing is left out because of a mark.
            CreationOrder::Mark => format!(
                "(SELECT json_extract(review.result, '$.metadata.{REVIEW_KEY}.score')
                  FROM jobs AS review
                  WHERE review.parent = jobs.creation AND review.state = ?5
                    AND json_extract(review.result, '$.metadata.{REVIEW_KEY}.score') IS NOT NULL
                  ORDER BY review.created_at DESC, review.rowid DESC LIMIT 1) DESC NULLS LAST,
                 {latest_first}"
            ),
        };
        // The first jobs the filters let through. `?2` and `?11` are the page, used by the
        // list only.
        let origins = "SELECT origin.id FROM jobs AS origin
                       WHERE origin.id = origin.creation
                         AND origin.state IN (?3, ?4, ?5)
                         AND (?1 IS NULL OR EXISTS (
                             SELECT 1 FROM json_each(origin.params) AS member
                             WHERE member.type = 'text' AND member.value LIKE ?1 ESCAPE '\\'))
                         AND (?6 IS NULL OR (origin.worker = ?7) = ?6)
                         AND (?10 IS NULL OR origin.source = ?10)
                         AND (?8 IS NULL OR ?8 = EXISTS (
                             SELECT 1 FROM jobs AS made, json_each(made.result, '$.artefacts') AS artefact
                             WHERE made.creation = origin.id AND made.state = ?5
                               AND json_extract(artefact.value, '$.role') = ?9))";
        let (ids, total): (Vec<String>, u32) = {
            let connection = self.connection();
            let (queued, running, succeeded) = (queued?, running?, succeeded?);
            let filters = params![
                pattern,
                query.limit,
                queued,
                running,
                succeeded,
                brought,
                CONTROL_PLANE,
                with_model,
                MODEL_ROLE,
                query.source
            ];
            // The count does not use `?2`: SQLite numbers its parameters up to the largest
            // one written, so the same values are bound.
            let total = connection.query_row(
                &format!("SELECT COUNT(*) FROM ({origins})"),
                filters,
                |row| row.get(0),
            )?;
            let mut statement = connection.prepare(&format!(
                "SELECT creation FROM jobs
                 WHERE creation IN ({origins})
                 GROUP BY creation
                 ORDER BY {order}
                 LIMIT ?2 OFFSET ?11"
            ))?;
            let page = params![
                pattern,
                query.limit,
                queued,
                running,
                succeeded,
                brought,
                CONTROL_PLANE,
                with_model,
                MODEL_ROLE,
                query.source,
                query.offset
            ];
            let rows = statement.query_map(page, |row| row.get(0))?;
            (rows.collect::<rusqlite::Result<_>>()?, total)
        };
        let mut creations = Vec::with_capacity(ids.len());
        for id in ids {
            creations.extend(self.creation(&id)?);
        }
        Ok((creations, total))
    }

    /// One creation, by the identifier of its first job.
    pub fn creation(&self, id: &str) -> Result<Option<Creation>> {
        let rows = self.select("WHERE creation = ?1 ORDER BY created_at, rowid", [id])?;
        let jobs: Vec<Job> = rows.into_iter().map(|(job, _lane)| job).collect();
        let updated_at = jobs.iter().map(|job| job.created_at).max();
        Ok(updated_at.map(|updated_at| Creation { id: id.to_string(), jobs, updated_at }))
    }

    /// The items of a prototype library that were imported: the job of the picture of each,
    /// by the identifier the item had in the prototype.
    pub fn prototype_items(&self) -> Result<std::collections::HashMap<String, String>> {
        let connection = self.connection();
        let mut statement = connection.prepare(
            "SELECT json_extract(params, '$.prototype'), id FROM jobs
             WHERE id = creation AND json_extract(params, '$.prototype') IS NOT NULL",
        )?;
        let rows = statement.query_map([], |row| Ok((row.get(0)?, row.get(1)?)))?;
        Ok(rows.collect::<rusqlite::Result<_>>()?)
    }

    /// A job and every job made from it, directly or not, oldest first. Empty when the job
    /// does not exist.
    pub fn line_from(&self, id: &str) -> Result<Vec<Job>> {
        line_from(&self.connection(), id)
    }

    /// Forgets a job and every job made from it, unless one of them is still queued or running,
    /// or a job that is reads one of their files, now or in a step of its chain: an edit of a
    /// picture is a creation of its own, yet the picture must stay until the edit has read it.
    /// Their files are the caller's business.
    pub fn delete_line(&self, id: &str) -> Result<LineDeletion> {
        let mut connection = self.connection();
        let line = line_from(&connection, id)?;
        if line.is_empty() {
            return Ok(LineDeletion::Missing);
        }
        if line.iter().any(|job| !job.state.is_final()) {
            return Ok(LineDeletion::AtWork);
        }
        let ids: HashSet<&str> = line.iter().map(|job| job.id.as_str()).collect();
        let (queued, running) = (keyword(&JobState::Queued)?, keyword(&JobState::Running)?);
        let at_work = select(&connection, "WHERE state IN (?1, ?2)", [queued, running])?;
        let reads_the_line = |job: &Job| {
            let read = lineage::jobs_read(&job.params);
            let to_read = lineage::jobs_read_by_steps(&job.then);
            read.into_iter().chain(to_read).any(|read| ids.contains(read))
        };
        if at_work.iter().any(|(job, _lane)| reads_the_line(job)) {
            return Ok(LineDeletion::AtWork);
        }
        let transaction = connection.transaction()?;
        for job in &line {
            transaction.execute("DELETE FROM jobs WHERE id = ?1", [&job.id])?;
        }
        transaction.commit()?;
        Ok(LineDeletion::Deleted(line.into_iter().map(|job| job.id).collect()))
    }

    fn select(&self, clause: &str, values: impl rusqlite::Params) -> Result<Vec<(Job, Lane)>> {
        select(&self.connection(), clause, values)
    }
}

/// What narrows and orders the library. The default is everything, most recently updated first.
#[derive(Debug, Clone, Copy)]
pub struct LibraryQuery<'a> {
    /// Only the creations whose first job has a text parameter (a prompt, a file name) that
    /// contains this; letters of the basic alphabet match in either case.
    pub search: Option<&'a str>,
    /// Only the creations whose picture was generated, or was brought by the user.
    pub picture: Option<PictureOrigin>,
    /// Only the creations with a finished 3D model, or without any.
    pub models: Option<ModelFilter>,
    /// Only the creations drawn from a file of this job: the pieces of a character, the edits
    /// of a picture.
    pub source: Option<&'a str>,
    pub order: CreationOrder,
    /// How many creations at most.
    pub limit: u32,
    /// How many creations to pass over first, in the order asked for.
    pub offset: u32,
}

impl Default for LibraryQuery<'_> {
    fn default() -> Self {
        Self {
            search: None,
            picture: None,
            models: None,
            source: None,
            order: CreationOrder::default(),
            limit: 100,
            offset: 0,
        }
    }
}

/// What became of a request to delete a job and what was made from it.
#[derive(Debug, PartialEq, Eq)]
pub enum LineDeletion {
    /// The job does not exist.
    Missing,
    /// A job of the line is queued or running: nothing was deleted.
    AtWork,
    /// The identifiers of the deleted jobs, oldest first.
    Deleted(Vec<String>),
}

// The functions below work on a connection that the caller holds, so that a method of the store
// can chain several of them as one step.

fn select(
    connection: &Connection,
    clause: &str,
    values: impl rusqlite::Params,
) -> Result<Vec<(Job, Lane)>> {
    let mut statement = connection.prepare(&format!("SELECT {COLUMNS} FROM jobs {clause}"))?;
    let rows = statement.query_map(values, read_job)?;
    Ok(rows.collect::<rusqlite::Result<_>>()?)
}

fn insert(connection: &Connection, job: &Job, lane: Lane) -> Result<()> {
    connection.execute(
        &format!(
            "INSERT INTO jobs ({COLUMNS})
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16)"
        ),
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
            job.parent,
            job.creation,
            optional_json(&Some(&job.then).filter(|steps| !steps.is_empty()))?,
            job.source,
        ],
    )?;
    Ok(())
}

fn parent_of(connection: &Connection, job_params: &serde_json::Value) -> Result<Option<Job>> {
    let mut texts: Vec<(&String, &str)> = job_params
        .as_object()
        .into_iter()
        .flatten()
        .filter_map(|(name, value)| Some((name, value.as_str()?)))
        .collect();
    // In the order of their names: the answer must not depend on how a client wrote its request.
    texts.sort_unstable();
    let Some(id) = lineage::source_job(texts.into_iter().map(|(_name, text)| text)) else {
        return Ok(None);
    };
    Ok(select(connection, "WHERE id = ?1", [id])?.into_iter().next().map(|(job, _lane)| job))
}

fn line_from(connection: &Connection, id: &str) -> Result<Vec<Job>> {
    let rows = select(
        connection,
        "WHERE id IN (
             WITH RECURSIVE line(id) AS (
                 SELECT id FROM jobs WHERE id = ?1
                 UNION
                 SELECT jobs.id FROM jobs JOIN line ON jobs.parent = line.id)
             SELECT id FROM line)
         ORDER BY created_at, rowid",
        [id],
    )?;
    Ok(rows.into_iter().map(|(job, _lane)| job).collect())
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
        parent: row.get(12)?,
        // Absent only while the store opens, before old jobs are linked.
        creation: row.get::<_, Option<String>>(13)?.unwrap_or_default(),
        then: read_optional_json(row, 14)?.unwrap_or_default(),
        source: row.get(15)?,
    };
    let lane = decode(3, from_keyword(&row.get::<_, String>(3)?))?;
    Ok((job, lane))
}

/// A `LIKE` pattern that finds `text` anywhere, with its own `%`, `_` and `\` taken literally.
fn like_pattern(text: &str) -> String {
    let mut pattern = String::with_capacity(text.len() + 2);
    pattern.push('%');
    for character in text.chars() {
        if matches!(character, '%' | '_' | '\\') {
            pattern.push('\\');
        }
        pattern.push(character);
    }
    pattern.push('%');
    pattern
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
    use glaise_protocol::api::Step;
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
            parent: None,
            creation: id.to_string(),
            source: None,
            then: Vec::new(),
        }
    }

    /// A job made from a file of `parent`, in the same creation.
    fn made_from(parent: &Job, id: &str, created_at: i64) -> Job {
        Job {
            task: "shape.generate".to_string(),
            params: json!({ "image": format!("jobs/{}/image.png", parent.id) }),
            parent: Some(parent.id.clone()),
            creation: parent.creation.clone(),
            ..job(id, created_at)
        }
    }

    fn ids(jobs: &[Job]) -> Vec<&str> {
        jobs.iter().map(|job| job.id.as_str()).collect()
    }

    #[test]
    fn a_job_comes_back_as_it_was_stored() {
        let store = Store::in_memory().unwrap();
        let mut stored = job("a", 10);
        stored.then = vec![Step {
            task: "shape.generate".into(),
            params: json!({ "preset": "game" }),
            param: "image".into(),
            role: "image".into(),
            files: Vec::new(),
            then: Vec::new(),
        }];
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

    /// Two creations: a teapot with a model and an export of it, then a cat with nothing yet.
    fn library() -> Store {
        let store = Store::in_memory().unwrap();
        let teapot = job("teapot", 10);
        let model = made_from(&teapot, "teapot-model", 20);
        let export = made_from(&model, "teapot-export", 40);
        let cat = Job { params: json!({ "file_name": "My 100%_cat.PNG" }), ..job("cat", 30) };
        for stored in [&teapot, &model, &cat, &export] {
            store.insert(stored, Lane::Gpu).unwrap();
        }
        store
    }

    #[test]
    fn a_long_library_is_read_page_by_page_and_says_how_long_it_is() {
        let store = library();
        let (all, total) = store.creations(&LibraryQuery::default()).unwrap();
        assert_eq!(total as usize, all.len());
        assert!(all.len() >= 2, "the fixture has several creations");

        let page = |offset| LibraryQuery { limit: 1, offset, ..LibraryQuery::default() };
        let (first, counted) = store.creations(&page(0)).unwrap();
        assert_eq!((ids_of(&first), counted), (vec![all[0].id.clone()], total));
        let (second, _) = store.creations(&page(1)).unwrap();
        assert_eq!(ids_of(&second), [all[1].id.clone()]);
        let (past_the_end, counted) = store.creations(&page(total)).unwrap();
        assert_eq!((past_the_end.len(), counted), (0, total));

        // The total follows the filters, not the page.
        let none = LibraryQuery { search: Some("no such thing"), ..LibraryQuery::default() };
        assert_eq!(store.creations(&none).unwrap(), (vec![], 0));
    }

    fn ids_of(creations: &[Creation]) -> Vec<String> {
        creations.iter().map(|creation| creation.id.clone()).collect()
    }

    #[test]
    fn a_creation_gathers_the_jobs_made_from_one_picture_oldest_first() {
        let store = library();
        let teapot = store.creation("teapot").unwrap().expect("a creation");
        assert_eq!(ids(&teapot.jobs), ["teapot", "teapot-model", "teapot-export"]);
        assert_eq!(teapot.updated_at, TimestampMs(40));
        assert_eq!(store.creation("teapot-model").unwrap(), None, "only a first job names one");
        assert_eq!(store.creation("missing").unwrap(), None);
    }

    #[test]
    fn creations_come_most_recently_updated_first() {
        let store = library();
        let all = store.creations(&LibraryQuery::default()).unwrap().0;
        // The teapot started first, but its export is the latest thing that happened.
        assert_eq!(all.iter().map(|c| c.id.as_str()).collect::<Vec<_>>(), ["teapot", "cat"]);
        let first = LibraryQuery { limit: 1, ..LibraryQuery::default() };
        assert_eq!(store.creations(&first).unwrap().0.len(), 1);
    }

    #[test]
    fn a_first_job_that_gave_nothing_is_not_a_creation_to_browse() {
        let store = library();
        for (id, state) in [
            ("failed", JobState::Failed),
            ("cancelled", JobState::Cancelled),
            ("interrupted", JobState::Interrupted),
            ("waiting", JobState::Queued),
            ("working", JobState::Running),
        ] {
            store.insert(&Job { state, ..job(id, 100) }, Lane::Gpu).unwrap();
        }
        let mut listed: Vec<String> = store
            .creations(&LibraryQuery::default())
            .unwrap()
            .0
            .into_iter()
            .map(|c| c.id)
            .collect();
        listed.sort();
        assert_eq!(listed, ["cat", "teapot", "waiting", "working"]);
        // It can still be read by its identifier, and so deleted.
        assert!(store.creation("failed").unwrap().is_some());
    }

    #[test]
    fn the_library_is_narrowed_by_where_the_picture_came_from_and_by_its_models() {
        use glaise_protocol::common::{Artefact, TaskResult};
        let store = Store::in_memory().unwrap();
        let done = |job: Job, role: &str| Job {
            state: JobState::Succeeded,
            result: Some(TaskResult {
                artefacts: vec![Artefact {
                    role: role.to_string(),
                    path: format!("jobs/{}/file", job.id),
                    media_type: "application/octet-stream".to_string(),
                    bytes: 1,
                }],
                ..TaskResult::default()
            }),
            ..job
        };
        // A generated picture with a finished model, a brought picture whose model failed, and
        // a generated picture with a model still at work.
        let teapot = done(job("teapot", 10), "image");
        let brought =
            Job { worker: CONTROL_PLANE.to_string(), ..done(job("brought", 20), "image") };
        let cat = Job { params: json!({ "prompt": "a cat" }), ..done(job("cat", 30), "image") };
        let failed = Job { state: JobState::Failed, ..made_from(&brought, "brought-model", 40) };
        let stored = [
            done(made_from(&teapot, "teapot-model", 50), "model"),
            failed,
            made_from(&cat, "cat-model", 60),
            teapot,
            brought,
            cat,
        ];
        for job in &stored {
            store.insert(job, Lane::Gpu).unwrap();
        }
        let found = |query: LibraryQuery<'_>| -> Vec<String> {
            store.creations(&query).unwrap().0.into_iter().map(|c| c.id).collect()
        };
        let all = LibraryQuery::default;

        assert_eq!(found(all()), ["cat", "teapot", "brought"]);
        let picture = |origin| LibraryQuery { picture: Some(origin), ..all() };
        assert_eq!(found(picture(PictureOrigin::Brought)), ["brought"]);
        assert_eq!(found(picture(PictureOrigin::Generated)), ["cat", "teapot"]);
        let models = |filter| LibraryQuery { models: Some(filter), ..all() };
        assert_eq!(found(models(ModelFilter::With)), ["teapot"]);
        assert_eq!(found(models(ModelFilter::Without)), ["cat", "brought"]);
        // Filters add up, with the search too.
        let both = LibraryQuery {
            picture: Some(PictureOrigin::Generated),
            ..models(ModelFilter::Without)
        };
        assert_eq!(found(both), ["cat"]);
        assert_eq!(found(LibraryQuery { search: Some("cat"), ..both }), ["cat"]);
        assert!(found(LibraryQuery { search: Some("teapot"), ..both }).is_empty());

        let ordered = |order| LibraryQuery { order, ..all() };
        assert_eq!(found(ordered(CreationOrder::Newest)), ["cat", "brought", "teapot"]);
        assert_eq!(found(ordered(CreationOrder::Oldest)), ["teapot", "brought", "cat"]);
    }

    #[test]
    fn the_library_can_be_read_best_mark_first() {
        use glaise_protocol::common::TaskResult;
        let store = Store::in_memory().unwrap();
        let picture = |id: &str, at: i64| Job { state: JobState::Succeeded, ..job(id, at) };
        // A review of `parent`'s picture that ended with `score`, or that failed without one.
        let review = |parent: &Job, id: &str, at: i64, score: Option<u8>| {
            let mut result = TaskResult::default();
            if let Some(score) = score {
                result.metadata.insert(REVIEW_KEY.to_string(), json!({ "score": score }));
            }
            Job {
                task: "image.review".to_string(),
                state: if score.is_some() { JobState::Succeeded } else { JobState::Failed },
                result: score.map(|_| result),
                ..made_from(parent, id, at)
            }
        };
        let (fair, good, unread, late) =
            (picture("fair", 10), picture("good", 20), picture("unread", 30), picture("late", 40));
        let stored = [
            // Reviewed twice: the latest review counts, not the best one.
            review(&fair, "fair-first", 50, Some(95)),
            review(&fair, "fair-second", 60, Some(61)),
            review(&good, "good-review", 70, Some(88)),
            // A review that failed gives no mark.
            review(&late, "late-review", 80, None),
            // A model is not a review, whatever its result says.
            made_from(&unread, "unread-model", 90),
            fair,
            good,
            unread,
            late,
        ];
        for job in &stored {
            store.insert(job, Lane::Gpu).unwrap();
        }
        let query = LibraryQuery { order: CreationOrder::Mark, ..LibraryQuery::default() };
        let found: Vec<String> =
            store.creations(&query).unwrap().0.into_iter().map(|c| c.id).collect();
        // Marked ones first, best first; then the others, latest activity first.
        assert_eq!(found, ["good", "fair", "unread", "late"]);
    }

    #[test]
    fn the_search_reads_the_texts_of_the_first_job_only() {
        let store = library();
        let found = |text: &str| -> Vec<String> {
            let query = LibraryQuery { search: Some(text), ..LibraryQuery::default() };
            store.creations(&query).unwrap().0.into_iter().map(|c| c.id).collect()
        };
        assert_eq!(found("TEAPOT"), ["teapot"], "letters match in either case");
        assert_eq!(found("cat.png"), ["cat"]);
        assert!(found("prompt").is_empty(), "the name of a parameter is not its text");
        assert!(found("jobs/teapot").is_empty(), "what a later job says is not searched");
        // `%` and `_` are ordinary characters of a file name, not wildcards.
        assert_eq!(found("100%_cat"), ["cat"]);
        assert!(found("100%xcat").is_empty());
        assert!(found("M_ 100").is_empty());
    }

    #[test]
    fn the_line_from_a_job_is_that_job_and_what_was_made_from_it() {
        let store = library();
        assert_eq!(
            ids(&store.line_from("teapot-model").unwrap()),
            ["teapot-model", "teapot-export"]
        );
        assert_eq!(
            ids(&store.line_from("teapot").unwrap()),
            ["teapot", "teapot-model", "teapot-export"]
        );
        assert!(store.line_from("missing").unwrap().is_empty());
    }

    /// `library()` with every job finished, as deleting asks.
    fn finished_library() -> Store {
        let store = library();
        store.connection().execute("UPDATE jobs SET state = 'succeeded'", []).unwrap();
        store
    }

    #[test]
    fn deleting_a_line_leaves_the_rest_of_its_creation() {
        let store = finished_library();
        let deleted = store.delete_line("teapot-model").unwrap();
        let gone = ["teapot-model".to_string(), "teapot-export".to_string()];
        assert_eq!(deleted, LineDeletion::Deleted(gone.to_vec()));
        let teapot = store.creation("teapot").unwrap().expect("a creation");
        assert_eq!(ids(&teapot.jobs), ["teapot"]);
        assert_eq!(store.get("teapot-export").unwrap(), None);
        assert_eq!(store.delete_line("teapot-model").unwrap(), LineDeletion::Missing);
    }

    #[test]
    fn a_line_with_a_job_at_work_is_not_deleted() {
        let store = finished_library();
        let running = Job { state: JobState::Running, ..job("teapot-model-2", 50) };
        let teapot = store.get("teapot").unwrap().expect("the job");
        let running = Job { parent: Some(teapot.id.clone()), creation: teapot.creation, ..running };
        store.insert(&running, Lane::Gpu).unwrap();

        assert_eq!(store.delete_line("teapot").unwrap(), LineDeletion::AtWork);
        assert!(store.get("teapot").unwrap().is_some(), "nothing was deleted");
        // Another branch of the same creation is not concerned.
        assert!(matches!(store.delete_line("teapot-model").unwrap(), LineDeletion::Deleted(_)));
    }

    #[test]
    fn a_new_job_is_linked_to_the_job_whose_file_it_is_given() {
        let store = library();
        let unlinked = Job {
            task: "shape.export".to_string(),
            params: json!({ "latent": "jobs/teapot-model/latent.npz" }),
            ..job("new-export", 60)
        };
        let stored = store.insert_linked(unlinked, Lane::Gpu, false, None).unwrap();
        assert_eq!(stored.parent.as_deref(), Some("teapot-model"));
        assert_eq!(stored.creation, "teapot");
        assert_eq!(store.get("new-export").unwrap(), Some(stored));

        // Without a file of a stored job, it starts a creation of its own.
        let alone = store.insert_linked(job("alone", 70), Lane::Gpu, false, None).unwrap();
        assert_eq!((alone.parent, alone.creation.as_str()), (None, "alone"));
    }

    #[test]
    fn a_job_without_a_file_joins_the_creation_it_is_attached_to() {
        let store = library();
        let garment = Job {
            task: "image.generate".to_string(),
            params: json!({ "prompt": "a red skirt" }),
            ..job("garment", 60)
        };
        let stored = store.insert_linked(garment, Lane::Gpu, false, Some("teapot-model")).unwrap();
        assert_eq!(stored.parent.as_deref(), Some("teapot-model"));
        assert_eq!(stored.creation, "teapot");

        let missing = store.insert_linked(job("orphan", 70), Lane::Gpu, false, Some("missing"));
        assert!(matches!(missing, Err(StoreError::MissingAttachment(_))));
        assert!(store.get("orphan").unwrap().is_none());

        // A file named in the parameters wins over the attachment.
        let export = Job {
            task: "shape.export".to_string(),
            params: json!({ "latent": "jobs/teapot-model/latent.npz" }),
            ..job("export", 70)
        };
        let stored = store.insert_linked(export, Lane::Gpu, false, Some("garment")).unwrap();
        assert_eq!(stored.parent.as_deref(), Some("teapot-model"));
    }

    #[test]
    fn a_task_that_starts_a_creation_survives_its_source() {
        let store = Store::in_memory().unwrap();
        // Finished jobs: one that still waits cannot be deleted.
        let picture = Job { state: JobState::Succeeded, ..job("picture", 10) };
        store.insert(&picture, Lane::Gpu).unwrap();
        let mut edit = Job { state: JobState::Succeeded, ..job("edit", 20) };
        edit.params = json!({ "image": "jobs/picture/image.png", "instruction": "no hat" });
        let edit = store.insert_linked(edit, Lane::Gpu, true, None).unwrap();
        assert_eq!((edit.parent.as_deref(), edit.creation.as_str()), (None, "edit"));
        assert_eq!(edit.source.as_deref(), Some("picture"));
        assert_eq!(store.get("edit").unwrap().unwrap().source.as_deref(), Some("picture"));

        // Two creations in the library, and deleting the first leaves the second.
        assert_eq!(store.creations(&LibraryQuery::default()).unwrap().0.len(), 2);
        let drawn_from = |source| {
            let query = LibraryQuery { source: Some(source), ..LibraryQuery::default() };
            let found = store.creations(&query).unwrap().0;
            found.into_iter().map(|creation| creation.id).collect::<Vec<_>>()
        };
        assert_eq!(drawn_from("picture"), ["edit"]);
        assert!(drawn_from("edit").is_empty());
        let LineDeletion::Deleted(gone) = store.delete_line("picture").unwrap() else {
            panic!("the picture should be deleted");
        };
        assert_eq!(gone, ["picture"]);
        assert!(store.get("edit").unwrap().is_some());
    }

    #[test]
    fn a_source_is_not_deleted_while_a_job_that_reads_it_waits() {
        let store = Store::in_memory().unwrap();
        let picture = Job { state: JobState::Succeeded, ..job("picture", 10) };
        store.insert(&picture, Lane::Gpu).unwrap();
        let mut edit = job("edit", 20);
        edit.params = json!({ "image": "jobs/picture/image.png", "instruction": "no hat" });
        store.insert_linked(edit, Lane::Gpu, true, None).unwrap();
        // A job given files of several jobs, the second being the picture.
        let mut merge = job("merge", 30);
        merge.params = json!({ "pieces": [{ "model": "jobs/other/model.glb" },
                                          { "model": "jobs/picture/image.png" }] });
        store.insert(&merge, Lane::Gpu).unwrap();

        assert_eq!(store.delete_line("picture").unwrap(), LineDeletion::AtWork);
        store
            .connection()
            .execute("UPDATE jobs SET state = 'cancelled' WHERE id = 'edit'", [])
            .unwrap();
        assert_eq!(store.delete_line("picture").unwrap(), LineDeletion::AtWork, "the merge waits");
        store
            .connection()
            .execute("UPDATE jobs SET state = 'failed' WHERE id = 'merge'", [])
            .unwrap();
        assert!(matches!(store.delete_line("picture").unwrap(), LineDeletion::Deleted(_)));
    }

    #[test]
    fn a_source_is_not_deleted_while_a_step_of_a_waiting_chain_names_it() {
        let store = Store::in_memory().unwrap();
        let picture = Job { state: JobState::Succeeded, ..job("picture", 10) };
        store.insert(&picture, Lane::Gpu).unwrap();
        // A 3D model of another picture, to be reviewed against this one once it is made.
        let mut shape = job("shape", 20);
        shape.params = json!({ "image": "jobs/other/image.png" });
        shape.then = vec![Step {
            task: "model.review".into(),
            params: json!({ "reference": "./jobs/picture/image.png" }),
            param: "model".into(),
            role: "model".into(),
            files: Vec::new(),
            then: Vec::new(),
        }];
        store.insert(&shape, Lane::Gpu).unwrap();

        assert_eq!(store.delete_line("picture").unwrap(), LineDeletion::AtWork);
        let failed = "UPDATE jobs SET state = 'failed' WHERE id = 'shape'";
        store.connection().execute(failed, []).unwrap();
        assert!(matches!(store.delete_line("picture").unwrap(), LineDeletion::Deleted(_)));
    }

    #[test]
    fn the_parent_is_the_stored_job_whose_file_the_parameters_name() {
        let store = library();
        let parent =
            store.parent_of(&json!({ "preset": "game", "latent": "jobs/teapot-model/latent.npz" }));
        assert_eq!(parent.unwrap().map(|job| job.id).as_deref(), Some("teapot-model"));
        // A path that looks like a job's but names none, and parameters without any path.
        assert_eq!(store.parent_of(&json!({ "image": "jobs/gone/image.png" })).unwrap(), None);
        assert_eq!(store.parent_of(&json!({ "prompt": "a teapot" })).unwrap(), None);
        assert_eq!(store.parent_of(&json!("not an object")).unwrap(), None);
    }

    #[test]
    fn jobs_stored_before_lineage_existed_are_linked_when_the_store_opens() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("glaise.db");
        {
            let store = Store::open(&path).unwrap();
            let teapot = job("teapot", 10);
            store.insert(&teapot, Lane::Gpu).unwrap();
            store.insert(&made_from(&teapot, "teapot-model", 20), Lane::Gpu).unwrap();
            // As a database written by the first version of the schema would be.
            store
                .connection()
                .execute("UPDATE jobs SET parent = NULL, creation = NULL", [])
                .unwrap();
        }
        let reopened = Store::open(&path).unwrap();
        let model = reopened.get("teapot-model").unwrap().expect("the job");
        assert_eq!(model.parent.as_deref(), Some("teapot"));
        assert_eq!(model.creation, "teapot");
        assert_eq!(reopened.get("teapot").unwrap().expect("the job").creation, "teapot");
    }

    #[test]
    fn chosen_budget_persists_until_cleared() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("settings.db");
        let budget = MemoryNeed { vram_mb: 4096, ram_mb: 8192 };
        let store = Store::open(&path).unwrap();
        assert_eq!(store.chosen_budget().unwrap(), None);
        store.choose_budget(Some(budget)).unwrap();
        drop(store);

        let store = Store::open(&path).unwrap();
        assert_eq!(store.chosen_budget().unwrap(), Some(budget));
        store.choose_budget(None).unwrap();
        assert_eq!(Store::open(&path).unwrap().chosen_budget().unwrap(), None);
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
