//! Importing a library of the prototype.
//!
//! The rule is in [`glaise_core::prototype`]: one item of the prototype becomes a picture, its
//! 3D models, their rigs and their clips, as jobs that have already succeeded. This module
//! carries it out: it finds the items of the folder the control plane was given, copies the
//! files each job keeps into the folder of that job, and stores the jobs. The library of the
//! prototype is only ever read.

use std::collections::HashMap;
use std::path::{Component, Path, PathBuf};
use std::sync::Arc;

use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use glaise_core::lineage::JOBS_DIR;
use glaise_core::prototype::{Planned, item_id, plan_item};
use glaise_protocol::api::{
    ApiError, CONTROL_PLANE, Event, ImportPrototype, Job, JobState, PrototypeImported,
    PrototypeLibrary, SkippedItem,
};
use glaise_protocol::common::{Artefact, ErrorCode, Lane, TaskResult};
use serde_json::Value;

use crate::api::Failure;
use crate::app::App;

/// How many items one request imports unless it says otherwise, and at most.
const DEFAULT_ITEMS: u32 = 10;
const MAX_ITEMS: u32 = 50;
/// The description of an item, in its folder.
const DESCRIPTION: &str = "meta.json";

/// The folder that holds one folder per item, found from what the configuration names: that
/// folder itself, or the data directory or the checkout of a prototype around it.
pub fn items_dir(given: &Path) -> Option<PathBuf> {
    ["", "items", "outputs/items", "data/outputs/items"]
        .into_iter()
        .map(|inside| given.join(inside))
        .find(|folder| has_items(folder))
}

fn has_items(folder: &Path) -> bool {
    std::fs::read_dir(folder)
        .is_ok_and(|entries| entries.flatten().any(|entry| is_item(&entry.path())))
}

/// Whether `path` is a file, and not a symbolic link to one.
///
/// A library may come from someone else. A link in it could point anywhere the control plane
/// can read (its environment under /proc, the Hugging Face token), and the copy would then be
/// served as a file of a job. Links are therefore never followed, to a file or to a folder.
fn is_plain_file(path: &Path) -> bool {
    std::fs::symlink_metadata(path).is_ok_and(|metadata| metadata.file_type().is_file())
}

/// Opens `path` for reading if it is a plain file, and if it is still that file once open.
///
/// The second look catches a link put in place of the file between the first look and the
/// opening: the file opened would then not be the one that was looked at.
#[cfg(unix)]
fn open_plain_file(path: &Path) -> Option<std::fs::File> {
    use std::os::unix::fs::MetadataExt;

    let seen = std::fs::symlink_metadata(path).ok().filter(|seen| seen.file_type().is_file())?;
    let file = std::fs::File::open(path).ok()?;
    let opened = file.metadata().ok()?;
    (opened.dev() == seen.dev() && opened.ino() == seen.ino()).then_some(file)
}

/// Opens `path` for reading if it is a plain file.
///
/// Windows can open a link itself instead of what it points to, so there is no first look to
/// compare with: whatever is at `path` when it is opened is opened without following it, and
/// a link (symbolic link or junction) is then not a plain file, and is refused. As on Unix,
/// this is about the last part of the path only: a folder above it is checked when it is
/// listed (`is_item`), not when the file is opened.
#[cfg(windows)]
fn open_plain_file(path: &Path) -> Option<std::fs::File> {
    use std::os::windows::fs::OpenOptionsExt;

    /// `FILE_FLAG_OPEN_REPARSE_POINT` of the Windows API: open a link, not its target.
    const OPEN_REPARSE_POINT: u32 = 0x0020_0000;
    let file =
        std::fs::OpenOptions::new().read(true).custom_flags(OPEN_REPARSE_POINT).open(path).ok()?;
    let opened = file.metadata().ok()?;
    opened.file_type().is_file().then_some(file)
}

/// Whether `name`, read in a description, is the name of one file: never a path out of the
/// folder of its item. No separator, no `.` or `..`, and nothing else the system reads as more
/// than a name: on Windows `C:photo.png` names a file of the current folder of drive `C:`,
/// and joining it to the folder of the item would forget that folder.
fn is_file_name(name: &str) -> bool {
    let mut parts = Path::new(name).components();
    let one_name = matches!((parts.next(), parts.next()), (Some(Component::Normal(_)), None));
    one_name && !name.contains(['/', '\\'])
}

/// Whether `path` is the folder of an item: a real folder that holds a description.
fn is_item(path: &Path) -> bool {
    std::fs::symlink_metadata(path).is_ok_and(|metadata| metadata.file_type().is_dir())
        && is_plain_file(&path.join(DESCRIPTION))
}

/// The items of a library, by the name of their folder, in order.
fn items_of(folder: &Path) -> std::io::Result<Vec<String>> {
    let mut names = Vec::new();
    for entry in std::fs::read_dir(folder)? {
        let entry = entry?;
        if is_item(&entry.path()) {
            names.extend(entry.file_name().into_string().ok());
        }
    }
    names.sort_unstable();
    Ok(names)
}

fn read_description(folder: &Path, item: &str) -> Result<Value, String> {
    let path = folder.join(item).join(DESCRIPTION);
    let text = std::fs::read_to_string(&path).map_err(|error| format!("unreadable: {error}"))?;
    serde_json::from_str(&text).map_err(|error| format!("not JSON: {error}"))
}

/// Copies the files of one item and builds its jobs, the picture first.
///
/// `known` gives the picture job of the items already imported, by their identifier in the
/// prototype: a piece or an edit points to the item it was drawn from when that item is here.
/// A job whose main file is missing is left out, with every job made from it.
fn import_item(
    item_folder: &Path,
    description: &Value,
    jobs_dir: &Path,
    known: &HashMap<String, String>,
) -> Result<Vec<Job>, String> {
    let plan = plan_item(description).map_err(|error| error.to_string())?;
    let mut made: HashMap<String, Job> = HashMap::new();
    let mut jobs: Vec<Job> = Vec::new();
    for planned in plan {
        let parent = match &planned.made_from {
            None => None,
            Some(given) => match made.get(&given.key) {
                Some(parent) => Some((parent, given)),
                None => continue, // What it is made from was left out.
            },
        };
        let id = uuid::Uuid::now_v7().simple().to_string();
        let Some(artefacts) = copy_files(item_folder, &planned, jobs_dir, &id)? else {
            if jobs.is_empty() {
                return Err("its picture file is missing".into());
            }
            continue;
        };
        let mut params = planned.params.clone();
        if let (Some((parent, given)), Some(params)) = (parent, params.as_object_mut()) {
            let file = parent.result.iter().flat_map(|result| &result.artefacts);
            if let Some(file) = file.into_iter().find(|artefact| artefact.role == given.role) {
                params.insert(given.param.into(), file.path.clone().into());
            }
        }
        let creation = jobs.first().map_or_else(|| id.clone(), |picture| picture.id.clone());
        let job = Job {
            id: id.clone(),
            task: planned.task.into(),
            params,
            state: JobState::Succeeded,
            worker: CONTROL_PLANE.into(),
            progress: None,
            result: Some(TaskResult { artefacts, metadata: planned.metadata, measure: None }),
            error: None,
            created_at: planned.created_at,
            started_at: Some(planned.created_at),
            ended_at: Some(planned.created_at),
            parent: parent.map(|(parent, _)| parent.id.clone()),
            creation,
            source: planned.source_item.as_ref().and_then(|item| known.get(item)).cloned(),
            then: Vec::new(),
        };
        made.insert(planned.key, job.clone());
        jobs.push(job);
    }
    Ok(jobs)
}

/// Copies the files a planned job keeps into `jobs/<id>/`. `None` when the main file (the
/// first) is not in the folder of the item; another missing file is simply not kept.
fn copy_files(
    item_folder: &Path,
    planned: &Planned,
    jobs_dir: &Path,
    id: &str,
) -> Result<Option<Vec<Artefact>>, String> {
    let mut artefacts = Vec::new();
    for (index, file) in planned.files.iter().enumerate() {
        let plain = is_file_name(&file.from);
        let opened = plain.then(|| open_plain_file(&item_folder.join(&file.from))).flatten();
        let Some(mut source) = opened else {
            if index == 0 {
                return Ok(None);
            }
            continue;
        };
        let folder = jobs_dir.join(id);
        let copied = std::fs::create_dir_all(&folder)
            .and_then(|()| std::fs::File::create(folder.join(file.name)))
            .and_then(|mut copy| std::io::copy(&mut source, &mut copy));
        let bytes = copied.map_err(|error| format!("could not copy {}: {error}", file.from))?;
        artefacts.push(Artefact {
            role: file.role.into(),
            path: format!("{JOBS_DIR}/{id}/{}", file.name),
            media_type: file.media_type.into(),
            bytes,
        });
    }
    Ok(Some(artefacts))
}

/// What one request did, before it is told to clients.
struct Batch {
    jobs: Vec<Job>,
    answer: PrototypeImported,
}

/// Imports up to `limit` items that are not here yet. Items drawn from another item (pieces,
/// edits) wait until the others are in, so that they find the item they come from.
///
/// The caller holds [`App::importing`]: a second batch waits for it, then finds the items of the
/// first already in.
fn import_batch(app: &App, folder: &Path, limit: u32) -> Result<Batch, String> {
    let mut known = app.store.prototype_items().map_err(|error| error.to_string())?;
    let names = items_of(folder).map_err(|error| error.to_string())?;
    let mut waiting = Vec::new();
    let mut skipped = Vec::new();
    for name in names {
        match read_description(folder, &name) {
            Ok(description) => match item_id(&description) {
                Some(id) if known.contains_key(id) => {}
                Some(_) => waiting.push((name, description)),
                None => skipped.push(SkippedItem { item: name, reason: "no identifier".into() }),
            },
            Err(reason) => skipped.push(SkippedItem { item: name, reason }),
        }
    }
    let drawn_from_another = |description: &Value| {
        plan_item(description).is_ok_and(|plan| plan.iter().any(|job| job.source_item.is_some()))
    };
    waiting.sort_by_cached_key(|(_, description)| drawn_from_another(description));

    let mut jobs = Vec::new();
    let mut imported = Vec::new();
    let mut failed = 0;
    for (name, description) in waiting.iter().take(limit as usize) {
        match import_item(&folder.join(name), description, &app.config.jobs_dir(), &known) {
            Ok(item_jobs) => {
                for job in &item_jobs {
                    // The lane only orders jobs that wait, and these never do.
                    app.store.insert(job, Lane::Cpu).map_err(|error| error.to_string())?;
                }
                if let (Some(id), Some(picture)) = (item_id(description), item_jobs.first()) {
                    known.insert(id.to_string(), picture.id.clone());
                    imported.push(picture.id.clone());
                }
                jobs.extend(item_jobs);
            }
            Err(reason) => {
                failed += 1;
                skipped.push(SkippedItem { item: name.clone(), reason });
            }
        }
    }
    // An item that could not be read stays out: it must not be counted as still to come.
    let remaining = waiting.len().saturating_sub(imported.len() + failed) as u32;
    Ok(Batch { jobs, answer: PrototypeImported { imported, skipped, remaining } })
}

fn library_of(app: &App) -> Option<PathBuf> {
    app.config.prototype_library.as_deref().and_then(items_dir)
}

/// Whether a library of the prototype can be imported, and how much of it already is.
#[utoipa::path(get, path = "/api/v1/imports/prototype", tag = "library", responses((status = 200, body = PrototypeLibrary)))]
pub(crate) async fn status(State(app): State<Arc<App>>) -> Result<Json<PrototypeLibrary>, Failure> {
    let Some(folder) = library_of(&app) else {
        return Ok(Json(PrototypeLibrary { available: false, items: 0, imported: 0 }));
    };
    let known = app.store.prototype_items()?;
    let counted = tokio::task::spawn_blocking(move || {
        let names = items_of(&folder).unwrap_or_default();
        let here = names
            .iter()
            .filter_map(|name| read_description(&folder, name).ok())
            .filter(|description| item_id(description).is_some_and(|id| known.contains_key(id)))
            .count();
        (names.len() as u32, here as u32)
    });
    let (items, imported) = counted.await.unwrap_or_default();
    Ok(Json(PrototypeLibrary { available: true, items, imported }))
}

/// Imports the next items of the library of the prototype: their pictures, 3D models, rigs
/// and clips become creations of this library, with their files copied. Call it again until
/// `remaining` is 0. An item that is already here is never imported twice: batches are imported
/// one at a time, and a request sent during another waits until the items of the other are stored.
#[utoipa::path(
    post, path = "/api/v1/imports/prototype", tag = "library", request_body = ImportPrototype,
    responses(
        (status = 200, body = PrototypeImported),
        (status = 404, body = ApiError, description = "No library of the prototype was given to the control plane")
    )
)]
pub(crate) async fn import(
    State(app): State<Arc<App>>,
    Json(request): Json<ImportPrototype>,
) -> Result<Json<PrototypeImported>, Failure> {
    let Some(folder) = library_of(&app) else {
        return Err(Failure::new(
            StatusCode::NOT_FOUND,
            ErrorCode::NotFound,
            "no library of the prototype was given to the control plane",
        ));
    };
    let limit = request.limit.unwrap_or(DEFAULT_ITEMS).clamp(1, MAX_ITEMS);
    // Waiting for the batch before this one holds no thread. The guard moves into the copy, so
    // that the batch keeps it until it is stored even if this client goes away.
    let one_at_a_time = Arc::clone(&app.importing).lock_owned().await;
    // Copying files takes seconds: it must not hold a thread of the server.
    let worker = Arc::clone(&app);
    let batch = tokio::task::spawn_blocking(move || {
        let _one_at_a_time = one_at_a_time;
        import_batch(&worker, &folder, limit)
    })
    .await;
    let batch = batch.map_err(|error| error.to_string()).and_then(|batch| batch);
    let batch = batch.map_err(|error| {
        tracing::error!(%error, "an import of the prototype library failed");
        Failure::new(StatusCode::INTERNAL_SERVER_ERROR, ErrorCode::Internal, error)
    })?;
    for job in batch.jobs {
        app.announce(Event::Job { job: Box::new(job) });
    }
    Ok(Json(batch.answer))
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    /// A library with one item: a picture, a model, a rig whose file is missing, and under
    /// that rig a clip that must then be left out too.
    fn library() -> tempfile::TempDir {
        let dir = tempfile::tempdir().unwrap();
        let item = dir.path().join("outputs/items/abc");
        std::fs::create_dir_all(&item).unwrap();
        let description = json!({
            "id": "abc", "created": 100.5, "prompt": "a teapot", "image": "image.png",
            "exports": [
                { "id": "e1", "preset": "jeu", "file": "model.glb", "views": "views.png" },
                { "id": "e2", "preset": "jeu", "file": "../../secret.glb" }
            ],
            "rigs": [{ "id": "r1", "export_id": "e1", "file": "rig.glb",
                       "anims": [{ "id": "a1", "prompt": "walks", "file": "clip.glb" }] }]
        });
        std::fs::write(item.join(DESCRIPTION), description.to_string()).unwrap();
        std::fs::write(item.join("image.png"), b"png").unwrap();
        std::fs::write(item.join("model.glb"), b"glTF").unwrap();
        std::fs::write(item.join("clip.glb"), b"glTF").unwrap();
        std::fs::write(dir.path().join("outputs/secret.glb"), b"no").unwrap();
        dir
    }

    #[test]
    fn the_items_folder_is_found_from_the_folders_around_it() {
        let dir = library();
        let expected = dir.path().join("outputs/items");
        assert_eq!(items_dir(dir.path()), Some(expected.clone()));
        assert_eq!(items_dir(&dir.path().join("outputs")), Some(expected.clone()));
        assert_eq!(items_dir(&expected), Some(expected.clone()));
        assert_eq!(items_dir(&expected.join("abc")), None);
        assert_eq!(items_of(&expected).unwrap(), ["abc"]);
    }

    #[test]
    fn an_item_is_copied_as_finished_jobs_and_what_lacks_its_file_is_left_out() {
        let dir = library();
        let folder = items_dir(dir.path()).unwrap();
        let jobs_dir = dir.path().join("jobs");
        let description = read_description(&folder, "abc").unwrap();
        let jobs = import_item(&folder.join("abc"), &description, &jobs_dir, &HashMap::new());
        let jobs = jobs.unwrap();

        // The second export names a file outside its folder, the rig has no file: both are
        // left out, and the clip goes with its rig.
        let tasks: Vec<&str> = jobs.iter().map(|job| job.task.as_str()).collect();
        assert_eq!(tasks, ["image.import", "shape.generate"]);
        let (picture, model) = (&jobs[0], &jobs[1]);
        assert_eq!(picture.creation, picture.id);
        assert_eq!((model.parent.as_ref(), &model.creation), (Some(&picture.id), &picture.id));
        assert_eq!(model.params["image"], format!("jobs/{}/image.png", picture.id));
        assert_eq!(picture.created_at.0, 100_500);
        assert!(jobs.iter().all(|job| job.state == JobState::Succeeded));

        // The optional board of views was missing: the model is kept without it.
        let artefacts = &model.result.as_ref().unwrap().artefacts;
        assert_eq!(artefacts.len(), 1);
        assert_eq!(artefacts[0].bytes, 4);
        assert!(jobs_dir.join(&model.id).join("model.glb").is_file());
    }

    #[test]
    fn a_name_from_a_description_is_one_file_name_and_never_a_path() {
        for name in ["image.png", "model 2.glb", "..image.png"] {
            assert!(is_file_name(name), "{name}");
        }
        for name in ["", ".", "..", "/etc/passwd", "../image.png", "a/b.png", "a\\b.png", "a/"] {
            assert!(!is_file_name(name), "{name}");
        }
        // A drive without a folder: Windows would read the file from elsewhere.
        #[cfg(windows)]
        assert!(!is_file_name("C:image.png"));
    }

    // Unix only: Windows lets an account make symbolic links only with a privilege or in
    // developer mode, which a developer's machine may not have.
    #[cfg(unix)]
    #[test]
    fn symbolic_links_are_never_followed_out_of_the_library() {
        use std::os::unix::fs::symlink;

        let dir = library();
        let folder = items_dir(dir.path()).unwrap();
        let outside = dir.path().join("outside");
        std::fs::create_dir_all(&outside).unwrap();
        std::fs::write(outside.join("secret"), b"GLAISE_ACCESS_TOKEN=secret").unwrap();

        // The model of the item is a link to a file outside the library: it is left out.
        let item = folder.join("abc");
        std::fs::remove_file(item.join("model.glb")).unwrap();
        symlink(outside.join("secret"), item.join("model.glb")).unwrap();
        let description = read_description(&folder, "abc").unwrap();
        let jobs_dir = dir.path().join("jobs");
        let jobs = import_item(&item, &description, &jobs_dir, &HashMap::new()).unwrap();
        let tasks: Vec<&str> = jobs.iter().map(|job| job.task.as_str()).collect();
        assert_eq!(tasks, ["image.import"]);

        // A picture that is a link makes the whole item refused.
        std::fs::remove_file(item.join("image.png")).unwrap();
        symlink(outside.join("secret"), item.join("image.png")).unwrap();
        let refused = import_item(&item, &description, &jobs_dir, &HashMap::new());
        assert_eq!(refused.unwrap_err(), "its picture file is missing");

        // An item whose folder is a link, or whose description is one, is not an item at all.
        let linked = dir.path().join("linked");
        std::fs::create_dir_all(&linked).unwrap();
        std::fs::write(linked.join(DESCRIPTION), r#"{"id": "linked", "image": "image.png"}"#)
            .unwrap();
        std::fs::write(linked.join("image.png"), b"png").unwrap();
        symlink(&linked, folder.join("linked")).unwrap();
        std::fs::create_dir_all(folder.join("described")).unwrap();
        symlink(linked.join(DESCRIPTION), folder.join("described").join(DESCRIPTION)).unwrap();
        assert_eq!(items_of(&folder).unwrap(), ["abc"]);
        let files: Vec<_> = std::fs::read_dir(&jobs_dir).unwrap().flatten().collect();
        let copied = files.iter().flat_map(|job| std::fs::read_dir(job.path()).unwrap().flatten());
        for file in copied {
            assert_ne!(std::fs::read(file.path()).unwrap(), b"GLAISE_ACCESS_TOKEN=secret");
        }
    }

    #[test]
    fn an_item_without_its_picture_file_is_refused() {
        let dir = library();
        let folder = items_dir(dir.path()).unwrap();
        std::fs::remove_file(folder.join("abc/image.png")).unwrap();
        let description = read_description(&folder, "abc").unwrap();
        let refused = import_item(&folder.join("abc"), &description, dir.path(), &HashMap::new());
        assert_eq!(refused.unwrap_err(), "its picture file is missing");
    }
}
