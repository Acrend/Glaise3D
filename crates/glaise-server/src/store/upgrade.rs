//! Opening a library that another version of Glaise3D wrote (ADR 0028).
//!
//! A newer library is refused untouched. An older one is copied, with SQLite's own `VACUUM INTO`
//! (a plain file copy could miss what still sits in the write-ahead log), and only then migrated.
//! The two most recent copies are kept.

use std::path::{Path, PathBuf};

use rusqlite::Connection;

use super::{Result, StoreError};

/// How many copies made before a migration are kept beside the database.
const COPIES_KEPT: usize = 2;

/// SQLite keeps one free integer per file, `user_version`: here, the number of migrations applied.
pub(super) fn applied_steps(connection: &Connection) -> Result<u32> {
    Ok(connection.pragma_query_value(None, "user_version", |row| row.get(0))?)
}

/// Fails when the file is further along than this version knows how to read.
pub(super) fn refuse_newer(applied: u32, known: u32) -> Result<()> {
    if applied > known {
        return Err(StoreError::Newer { found: applied, known });
    }
    Ok(())
}

/// Copies a library that is about to be migrated. A fresh database (step 0) has nothing to
/// keep, and a library that is up to date needs no copy.
pub(super) fn copy_before_migrating(
    connection: &Connection,
    path: &Path,
    applied: u32,
    known: u32,
) -> Result<()> {
    if applied == 0 || applied >= known {
        return Ok(());
    }
    let prefix = copy_prefix(path);
    let target = path.with_file_name(format!("{prefix}{}", applied + 1));
    copy_to(connection, &target)
        .map_err(|reason| StoreError::Copy { path: target.clone(), reason })?;
    tracing::info!(
        copy = %target.display(),
        from = applied,
        to = known,
        "the library is older than this version: it was copied before being upgraded"
    );
    forget_old_copies(path, &prefix);
    Ok(())
}

fn copy_prefix(path: &Path) -> String {
    let name =
        path.file_name().map_or_else(String::new, |name| name.to_string_lossy().into_owned());
    format!("{name}.before-step-")
}

fn copy_to(connection: &Connection, target: &Path) -> std::result::Result<(), String> {
    let text = target.to_str().ok_or("the path is not valid text")?;
    // `VACUUM INTO` refuses to write over a file: one left by an earlier try is stale.
    if target.exists() {
        std::fs::remove_file(target).map_err(|error| error.to_string())?;
    }
    connection.execute("VACUUM INTO ?1", [text]).map_err(|error| error.to_string())?;
    Ok(())
}

/// Deletes all but the most recent copies, the most recent being the highest step. A copy that
/// cannot be deleted is only worth a warning: the upgrade is safe without it.
fn forget_old_copies(path: &Path, prefix: &str) {
    let directory = path.parent().filter(|parent| !parent.as_os_str().is_empty());
    let Ok(entries) = std::fs::read_dir(directory.unwrap_or(Path::new("."))) else {
        return;
    };
    let mut copies: Vec<(u32, PathBuf)> = entries
        .flatten()
        .filter_map(|entry| {
            let name = entry.file_name().to_string_lossy().into_owned();
            let step = name.strip_prefix(prefix)?.parse().ok()?;
            Some((step, entry.path()))
        })
        .collect();
    copies.sort_by_key(|(step, _)| std::cmp::Reverse(*step));
    for (_, old) in copies.into_iter().skip(COPIES_KEPT) {
        if let Err(error) = std::fs::remove_file(&old) {
            tracing::warn!(copy = %old.display(), %error, "could not delete an old copy of the library");
        }
    }
}

#[cfg(test)]
mod tests {
    use glaise_protocol::api::{JobState, ModelFilter};
    use glaise_protocol::common::Lane;
    use rusqlite::params;
    use serde_json::json;

    use super::super::{LibraryQuery, MIGRATIONS, Store};
    use super::*;

    /// Migrations that existed when version 0.5.0 was released (commit `6a07164`): the jobs
    /// table, lineage, and the steps a job is followed by. Settings and sources came later.
    const MIGRATIONS_OF_0_5_0: usize = 3;

    /// Creates a database as an older version left it: its first `steps` migrations.
    fn database_at(path: &Path, steps: usize) -> Connection {
        let connection = Connection::open(path).unwrap();
        connection.pragma_update(None, "journal_mode", "WAL").unwrap();
        for (version, migration) in (1u32..).zip(&MIGRATIONS[..steps]) {
            connection.execute_batch(migration).unwrap();
            connection.pragma_update(None, "user_version", version).unwrap();
        }
        connection
    }

    struct Row<'a> {
        id: &'a str,
        task: &'a str,
        params: serde_json::Value,
        state: &'a str,
        result: Option<serde_json::Value>,
        error: Option<serde_json::Value>,
        created_at: i64,
        parent: Option<&'a str>,
        creation: &'a str,
        then: Option<serde_json::Value>,
    }

    /// Inserts a job with the columns of version 0.5.0 (no `source`).
    fn insert(connection: &Connection, row: Row<'_>) {
        connection
            .execute(
                "INSERT INTO jobs (id, task, worker, lane, params, state, result, error,
                                   created_at, parent, creation, then_steps)
                 VALUES (?1, ?2, 'w', 'gpu', ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10)",
                params![
                    row.id,
                    row.task,
                    row.params.to_string(),
                    row.state,
                    row.result.map(|value| value.to_string()),
                    row.error.map(|value| value.to_string()),
                    row.created_at,
                    row.parent,
                    row.creation,
                    row.then.map(|value| value.to_string()),
                ],
            )
            .unwrap();
    }

    /// A small library: a picture, a 3D model made from it, a failed picture, and a request
    /// whose picture still has steps to follow.
    fn library_of_0_5_0(path: &Path) {
        let connection = database_at(path, MIGRATIONS_OF_0_5_0);
        let picture = json!({
            "artefacts": [{ "role": "image", "path": "jobs/pic/image.png",
                            "media_type": "image/png", "bytes": 1200 }],
            "metadata": { "seed": 7 }
        });
        let model = json!({
            "artefacts": [
                { "role": "model", "path": "jobs/mod/model.glb",
                  "media_type": "model/gltf-binary", "bytes": 90000 },
                { "role": "preview", "path": "jobs/mod/preview.png",
                  "media_type": "image/png", "bytes": 800 }
            ],
            "metadata": { "faces": 20000 }
        });
        let steps =
            json!([{ "task": "shape.generate", "params": {}, "param": "image", "role": "image" }]);
        let first = |id, created_at, state, result, error, then| Row {
            id,
            task: "image.generate",
            params: json!({ "prompt": id }),
            state,
            result,
            error,
            created_at,
            parent: None,
            creation: id,
            then,
        };
        insert(&connection, first("pic", 10, "succeeded", Some(picture), None, None));
        insert(
            &connection,
            Row {
                id: "mod",
                task: "shape.generate",
                params: json!({ "image": "jobs/pic/image.png" }),
                state: "succeeded",
                result: Some(model),
                error: None,
                created_at: 20,
                parent: Some("pic"),
                creation: "pic",
                then: None,
            },
        );
        let error = json!({ "code": "internal", "message": "the worker crashed" });
        insert(&connection, first("bad", 30, "failed", None, Some(error), None));
        insert(&connection, first("chain", 40, "queued", None, None, Some(steps)));
    }

    fn copies_beside(path: &Path) -> Vec<String> {
        let prefix = copy_prefix(path);
        let mut names: Vec<String> = std::fs::read_dir(path.parent().unwrap())
            .unwrap()
            .flatten()
            .map(|entry| entry.file_name().to_string_lossy().into_owned())
            .filter(|name| name.starts_with(&prefix))
            .collect();
        names.sort();
        names
    }

    #[test]
    fn a_library_left_by_version_0_5_0_opens_and_is_kept_whole() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("glaise.db");
        library_of_0_5_0(&path);

        let store = Store::open(&path).unwrap();

        // Nothing lost, nothing changed on the way.
        let model = store.get("mod").unwrap().unwrap();
        assert_eq!(model.state, JobState::Succeeded);
        assert_eq!(model.parent.as_deref(), Some("pic"));
        let result = model.result.unwrap();
        assert_eq!(result.artefacts.len(), 2);
        assert_eq!(result.metadata["faces"], 20000);
        let failed = store.get("bad").unwrap().unwrap();
        assert_eq!(failed.state, JobState::Failed);
        assert_eq!(failed.error.unwrap().message, "the worker crashed");
        let chain = store.get("chain").unwrap().unwrap();
        assert_eq!(chain.then.len(), 1);
        assert_eq!(chain.then[0].task, "shape.generate");
        assert_eq!(store.recent(10).unwrap().len(), 4);

        // The library lists them: the failed first job is no creation to browse.
        let (creations, total) = store.creations(&LibraryQuery::default()).unwrap();
        assert_eq!(total, 2);
        let picture = creations.iter().find(|creation| creation.id == "pic").unwrap();
        assert_eq!(picture.jobs.len(), 2);
        let (with_model, _) = store
            .creations(&LibraryQuery { models: Some(ModelFilter::With), ..Default::default() })
            .unwrap();
        assert_eq!(with_model.len(), 1);

        // What the later migrations added has its default.
        assert!(model.source.is_none());
        assert_eq!(store.chosen_budget().unwrap(), None);

        // The copy is the library as it was, at the step it was left.
        assert_eq!(copies_beside(&path), vec!["glaise.db.before-step-4"]);
        let copy = Connection::open(path.with_file_name("glaise.db.before-step-4")).unwrap();
        assert_eq!(applied_steps(&copy).unwrap() as usize, MIGRATIONS_OF_0_5_0);
        let jobs: i64 = copy.query_row("SELECT COUNT(*) FROM jobs", [], |row| row.get(0)).unwrap();
        assert_eq!(jobs, 4);

        // Opening again, now up to date, makes no second copy.
        drop(store);
        Store::open(&path).unwrap();
        assert_eq!(copies_beside(&path), vec!["glaise.db.before-step-4"]);
    }

    #[test]
    fn a_library_written_by_a_newer_version_is_refused_untouched() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("glaise.db");
        let connection = database_at(&path, MIGRATIONS.len());
        let newer = MIGRATIONS.len() as u32 + 3;
        connection.pragma_update(None, "user_version", newer).unwrap();
        drop(connection);
        let before = std::fs::read(&path).unwrap();

        let Err(error) = Store::open(&path) else { panic!("a newer library must be refused") };

        assert!(matches!(error, StoreError::Newer { found, known }
            if found == newer && known == MIGRATIONS.len() as u32));
        let message = error.to_string();
        assert!(message.contains("newer version of Glaise3D"), "{message}");
        assert!(message.contains(&format!("step {newer}")), "{message}");
        assert!(message.contains(&format!("knows {}", MIGRATIONS.len())), "{message}");
        assert_eq!(std::fs::read(&path).unwrap(), before);
        assert!(copies_beside(&path).is_empty());
    }

    #[test]
    fn a_fresh_database_and_an_up_to_date_one_are_not_copied() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("glaise.db");
        Store::open(&path).unwrap();
        Store::open(&path).unwrap();
        assert!(copies_beside(&path).is_empty());
    }

    #[test]
    fn only_the_two_most_recent_copies_are_kept() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("glaise.db");
        // Libraries left at steps 1, 2 and 3 are each upgraded in turn, as three releases would.
        for steps in 1..=MIGRATIONS_OF_0_5_0 {
            drop(database_at(&path, steps));
            Store::open(&path).unwrap();
            std::fs::remove_file(&path).unwrap();
            for suffix in ["-wal", "-shm"] {
                drop(std::fs::remove_file(directory.path().join(format!("glaise.db{suffix}"))));
            }
        }
        assert_eq!(
            copies_beside(&path),
            vec!["glaise.db.before-step-3", "glaise.db.before-step-4"]
        );
    }

    #[test]
    fn a_failed_copy_stops_the_upgrade() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("glaise.db");
        drop(database_at(&path, MIGRATIONS_OF_0_5_0));
        // A folder where the copy must go: it cannot be replaced by a file.
        std::fs::create_dir(path.with_file_name("glaise.db.before-step-4")).unwrap();

        let Err(error) = Store::open(&path) else { panic!("the copy cannot be made") };

        assert!(matches!(error, StoreError::Copy { .. }), "{error}");
        let connection = Connection::open(&path).unwrap();
        assert_eq!(applied_steps(&connection).unwrap() as usize, MIGRATIONS_OF_0_5_0);
    }

    /// Lane is stored as a keyword: a job inserted as the old version did reads back.
    #[test]
    fn the_lane_of_an_old_job_reads_back() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("glaise.db");
        library_of_0_5_0(&path);
        let store = Store::open(&path).unwrap();
        let active = store.active().unwrap();
        assert_eq!(active.len(), 1);
        assert_eq!(active[0].1, Lane::Gpu);
    }
}
