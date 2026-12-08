//! The Hugging Face token the user may enter in the interface (ADR 0032).
//!
//! It is kept in a file of its own, `secrets/hugging-face-token` in the data directory, readable
//! by the owner only. It is not in the database: the database is copied by the upgrade backup and
//! exported by users, and a secret must not travel with them. The token is never returned by the
//! API, never logged, and never part of an error: only [`Secret`] carries it, and its `Debug`
//! form hides it.

use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};

use axum::extract::State;
use axum::{Json, Router};
use glaise_protocol::api::{HuggingFaceSource, HuggingFaceState, SetHuggingFaceToken};
use glaise_protocol::common::{ErrorCode, Secret};

use crate::api::Failure;
use crate::app::App;
use crate::engine;

/// Folder of the data directory that holds secrets.
const SECRETS_DIR: &str = "secrets";
const TOKEN_FILE: &str = "hugging-face-token";
/// A token of the Hub is about forty characters; this only stops absurd input.
const MAX_TOKEN_CHARS: usize = 512;

/// Where the token is kept, and the environment's own token, which is the fallback.
pub struct TokenStore {
    directory: PathBuf,
    environment: Option<Secret>,
    /// Counts every change, so that the engine knows which workers have not heard of the last one.
    changes: AtomicU64,
}

impl TokenStore {
    pub fn new(data_dir: &Path, environment: Option<&Secret>) -> Self {
        Self {
            directory: data_dir.join(SECRETS_DIR),
            environment: environment.filter(|token| !token.expose().trim().is_empty()).cloned(),
            changes: AtomicU64::new(0),
        }
    }

    fn file(&self) -> PathBuf {
        self.directory.join(TOKEN_FILE)
    }

    /// The token entered in the interface, if any. A file that cannot be read counts as absent.
    pub fn stored(&self) -> Option<Secret> {
        let text = std::fs::read_to_string(self.file()).ok()?;
        let token = text.trim();
        (!token.is_empty()).then(|| Secret::new(token))
    }

    /// The token to send to the workers, with the number of the change it belongs to. The number
    /// is read first: a change made in between is seen again at the next check.
    pub fn for_workers(&self) -> (u64, Option<Secret>) {
        (self.changes.load(Ordering::SeqCst), self.stored())
    }

    pub fn state(&self) -> HuggingFaceState {
        let source = if self.file().exists() {
            Some(HuggingFaceSource::Interface)
        } else if self.environment.is_some() {
            Some(HuggingFaceSource::Environment)
        } else {
            None
        };
        HuggingFaceState { configured: source.is_some(), source }
    }

    /// Writes the token: a temporary file, closed and then renamed, so that a reader never sees
    /// half of it.
    pub fn save(&self, token: &Secret) -> std::io::Result<()> {
        create_private_directory(&self.directory)?;
        let temporary = self.directory.join(format!("{TOKEN_FILE}.tmp"));
        let written = write_private_file(&temporary, token.expose())
            .and_then(|()| std::fs::rename(&temporary, self.file()));
        if written.is_err() {
            let _ = std::fs::remove_file(&temporary);
        }
        written?;
        self.changes.fetch_add(1, Ordering::SeqCst);
        Ok(())
    }

    /// Forgets the token. Nothing to forget is not an error.
    pub fn forget(&self) -> std::io::Result<()> {
        match std::fs::remove_file(self.file()) {
            Ok(()) => {}
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
            Err(error) => return Err(error),
        }
        self.changes.fetch_add(1, Ordering::SeqCst);
        Ok(())
    }
}

#[cfg(unix)]
fn create_private_directory(path: &Path) -> std::io::Result<()> {
    use std::os::unix::fs::{DirBuilderExt, PermissionsExt};
    std::fs::DirBuilder::new().recursive(true).mode(0o700).create(path)?;
    // A folder made by an earlier version, or by hand, keeps its own mode: tighten it.
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(0o700))
}

// On Windows no code changes the ACL of the folder or of the file: each gets, as any new file
// there, the access rights its parent folder hands down, so the folder gets those of the data
// directory. The desktop application is meant to keep that one under `%LOCALAPPDATA%\Glaise3D`,
// which only its user (and the administrators) can read by default; a data directory put
// somewhere else is as private as that place.
#[cfg(not(unix))]
fn create_private_directory(path: &Path) -> std::io::Result<()> {
    std::fs::create_dir_all(path)
}

#[cfg(unix)]
fn write_private_file(path: &Path, text: &str) -> std::io::Result<()> {
    use std::os::unix::fs::OpenOptionsExt;
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(true)
        .mode(0o600)
        .open(path)?;
    file.write_all(text.as_bytes())?;
    file.sync_all()
}

#[cfg(not(unix))]
fn write_private_file(path: &Path, text: &str) -> std::io::Result<()> {
    let mut file = std::fs::File::create(path)?;
    file.write_all(text.as_bytes())?;
    file.sync_all()
}

/// Why a token is refused, without repeating it.
fn refusal(token: &str) -> Option<&'static str> {
    if token.is_empty() {
        Some("the token is empty")
    } else if token.chars().any(|c| c.is_whitespace() || c.is_control()) {
        Some("the token must not contain spaces or line breaks")
    } else if token.chars().count() > MAX_TOKEN_CHARS {
        Some("the token is too long")
    } else {
        None
    }
}

pub(crate) fn routes() -> Router<Arc<App>> {
    use axum::routing::get;
    Router::new().route("/api/v1/settings/hugging-face", get(state).put(set).delete(forget))
}

/// Whether a Hugging Face token is set, and where it comes from. Never the token.
#[utoipa::path(
    get, path = "/api/v1/settings/hugging-face", tag = "settings",
    responses((status = 200, body = HuggingFaceState))
)]
pub(crate) async fn state(State(app): State<Arc<App>>) -> Json<HuggingFaceState> {
    Json(app.hugging_face.state())
}

/// Store the token the workers use for the Hub, and send it to them at once.
#[utoipa::path(
    put, path = "/api/v1/settings/hugging-face", tag = "settings", request_body = SetHuggingFaceToken,
    responses(
        (status = 200, body = HuggingFaceState),
        (status = 400, description = "An empty token, or one with spaces", body = glaise_protocol::api::ApiError),
    )
)]
pub(crate) async fn set(
    State(app): State<Arc<App>>,
    Json(request): Json<SetHuggingFaceToken>,
) -> Result<Json<HuggingFaceState>, Failure> {
    if let Some(reason) = refusal(request.token.expose()) {
        return Err(Failure::new(
            axum::http::StatusCode::BAD_REQUEST,
            ErrorCode::InvalidParams,
            reason,
        ));
    }
    app.hugging_face.save(&request.token).map_err(storage_failure)?;
    engine::send_hugging_face_token(&app).await;
    Ok(Json(app.hugging_face.state()))
}

/// Forget the stored token: the workers go back to their own environment.
#[utoipa::path(
    delete, path = "/api/v1/settings/hugging-face", tag = "settings",
    responses((status = 200, body = HuggingFaceState))
)]
pub(crate) async fn forget(State(app): State<Arc<App>>) -> Result<Json<HuggingFaceState>, Failure> {
    app.hugging_face.forget().map_err(storage_failure)?;
    engine::send_hugging_face_token(&app).await;
    Ok(Json(app.hugging_face.state()))
}

/// The reason is logged by kind only: an I/O error may name a path, never the token.
fn storage_failure(error: std::io::Error) -> Failure {
    tracing::error!(kind = ?error.kind(), "cannot write the Hugging Face token file");
    Failure::new(
        axum::http::StatusCode::INTERNAL_SERVER_ERROR,
        ErrorCode::Internal,
        "the token could not be saved in the data folder",
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use tempfile::TempDir;

    fn open_store(environment: Option<&str>) -> (TempDir, TokenStore) {
        let dir = TempDir::new().unwrap();
        let store = TokenStore::new(dir.path(), environment.map(Secret::new).as_ref());
        (dir, store)
    }

    #[test]
    fn the_source_is_the_file_first_then_the_environment() {
        let (_dir, store) = open_store(Some("hf_env"));
        assert_eq!(store.state().source, Some(HuggingFaceSource::Environment));
        store.save(&Secret::new("hf_file")).unwrap();
        assert_eq!(store.state().source, Some(HuggingFaceSource::Interface));
        store.forget().unwrap();
        assert_eq!(store.state().source, Some(HuggingFaceSource::Environment));

        let (_dir, bare) = open_store(Some("  "));
        assert_eq!(bare.state(), HuggingFaceState { configured: false, source: None });
    }

    #[test]
    fn the_environment_token_is_not_sent_to_workers() {
        let (_dir, store) = open_store(Some("hf_env"));
        assert!(store.stored().is_none());
        store.save(&Secret::new("hf_file")).unwrap();
        assert_eq!(store.stored().unwrap().expose(), "hf_file");
    }

    #[test]
    fn every_change_is_counted_and_forgetting_twice_is_fine() {
        let (_dir, store) = open_store(None);
        assert_eq!(store.for_workers().0, 0);
        store.save(&Secret::new("hf_a")).unwrap();
        store.forget().unwrap();
        store.forget().unwrap();
        assert_eq!(store.for_workers().0, 3);
    }

    #[test]
    fn a_new_token_replaces_the_file_and_no_temporary_file_is_left() {
        let (dir, store) = open_store(None);
        store.save(&Secret::new("hf_a")).unwrap();
        store.save(&Secret::new("hf_b")).unwrap();
        let folder = dir.path().join(SECRETS_DIR);
        let names: Vec<_> = std::fs::read_dir(&folder).unwrap().collect();
        assert_eq!(names.len(), 1);
        assert_eq!(std::fs::read_to_string(folder.join(TOKEN_FILE)).unwrap(), "hf_b");
    }

    // Unix modes only: on Windows the files inherit the ACL of the data directory (see
    // `create_private_directory`), which no code here sets.
    #[cfg(unix)]
    #[test]
    fn the_folder_and_the_file_are_private() {
        use std::os::unix::fs::PermissionsExt;
        let (dir, store) = open_store(None);
        store.save(&Secret::new("hf_a")).unwrap();
        store.save(&Secret::new("hf_b")).unwrap();
        let mode = |path: PathBuf| std::fs::metadata(path).unwrap().permissions().mode() & 0o777;
        let folder = dir.path().join(SECRETS_DIR);
        assert_eq!(mode(folder.clone()), 0o700);
        assert_eq!(mode(folder.join(TOKEN_FILE)), 0o600);
    }

    #[test]
    fn empty_tokens_and_tokens_with_spaces_are_refused_without_being_quoted() {
        assert!(refusal("hf_ok").is_none());
        for bad in ["", "hf a", "hf_a\n", "hf\ta", &"x".repeat(MAX_TOKEN_CHARS + 1)] {
            let reason = refusal(bad).expect("refused");
            assert!(!reason.contains("hf"), "{reason}");
        }
    }
}
