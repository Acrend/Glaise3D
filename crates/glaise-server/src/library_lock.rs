//! One control plane per library.
//!
//! Two control planes on the same data directory would each run their own queue over the same
//! jobs: the second one finds a job the first is running, does not know the worker that runs
//! it, and marks it interrupted. It happens without anyone meaning it: the demo of the Linux
//! archive and the desktop application keep the same library, and each falls back on another
//! port when the first is taken.
//!
//! So the control plane holds a lock on a file of the library for as long as it runs. The
//! system takes the lock back when the process ends, however it ends: a control plane that was
//! killed leaves nothing to clean before the next start.

use std::fs::{File, OpenOptions, TryLockError};
use std::path::Path;

use anyhow::Context;

/// Name of the locked file inside the data directory. It stays there, empty, between runs.
pub const LOCK_FILE: &str = "glaise.lock";

/// The lock on a library, held until the value is dropped.
#[derive(Debug)]
pub struct LibraryLock {
    /// Never read: keeping the file open is what keeps the lock.
    _held: Option<File>,
}

impl LibraryLock {
    /// Takes the lock on the library in `data_dir`, which must exist. Refuses, with the reason,
    /// when another control plane holds it.
    ///
    /// A file system that cannot lock at all (some network shares) is no reason to refuse the
    /// library: the control plane says so in its log and runs without this protection.
    pub fn take(data_dir: &Path) -> anyhow::Result<Self> {
        let path = data_dir.join(LOCK_FILE);
        let file = OpenOptions::new()
            .create(true)
            .truncate(false)
            .write(true)
            .open(&path)
            .with_context(|| format!("cannot create {}", path.display()))?;
        match file.try_lock() {
            Ok(()) => Ok(Self { _held: Some(file) }),
            Err(TryLockError::WouldBlock) => anyhow::bail!(
                "another Glaise3D is already running on the library {}: stop it first, or give \
                 this one a library of its own (--data-dir)",
                data_dir.display()
            ),
            Err(TryLockError::Error(error)) => {
                tracing::warn!(
                    %error,
                    library = %data_dir.display(),
                    "this library cannot be locked: nothing will stop a second Glaise3D from \
                     running on it at the same time"
                );
                Ok(Self { _held: None })
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_library_is_held_by_one_control_plane_at_a_time() {
        let library = tempfile::tempdir().unwrap();
        let first = LibraryLock::take(library.path()).expect("the library is free");

        let refusal = LibraryLock::take(library.path()).expect_err("the library is taken");
        let message = refusal.to_string();
        assert!(message.contains("already running"), "{message}");
        assert!(message.contains(&library.path().display().to_string()), "{message}");

        // Given back with the control plane that held it; the file itself stays.
        drop(first);
        assert!(library.path().join(LOCK_FILE).is_file());
        LibraryLock::take(library.path()).expect("the library is free again");
    }

    #[test]
    fn two_libraries_do_not_know_each_other() {
        let (one, other) = (tempfile::tempdir().unwrap(), tempfile::tempdir().unwrap());
        let _first = LibraryLock::take(one.path()).expect("the first library is free");
        LibraryLock::take(other.path()).expect("the second library is free");
    }

    #[test]
    fn a_library_that_does_not_exist_is_an_error_that_names_it() {
        let library = tempfile::tempdir().unwrap();
        let missing = library.path().join("missing");
        let message = LibraryLock::take(&missing).expect_err("no folder").to_string();
        assert!(message.contains(&missing.join(LOCK_FILE).display().to_string()), "{message}");
    }
}
