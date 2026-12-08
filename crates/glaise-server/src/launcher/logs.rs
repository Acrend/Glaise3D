//! The log of each worker process: `<data directory>/logs/<worker>.log`.
//!
//! A worker writes there what it would print in a terminal. The file is appended to across
//! restarts, so the last lines before a failure stay readable. It is turned over only when a
//! worker starts: past [`TURNED_OVER_AT`], the file becomes `<worker>.log.1` (replacing the one
//! before) and a new one begins. Two files per worker at most.

use std::fs::{File, OpenOptions};
use std::io;
use std::path::{Path, PathBuf};

/// Size from which the log of a worker is turned over at its next start.
const TURNED_OVER_AT: u64 = 8 * 1024 * 1024;

pub fn path(dir: &Path, worker: &str) -> PathBuf {
    dir.join(format!("{worker}.log"))
}

/// Opens the log of a worker to add to it, turning it over first when it has grown too long.
pub fn open(dir: &Path, worker: &str) -> io::Result<File> {
    open_turning_over_at(dir, worker, TURNED_OVER_AT)
}

fn open_turning_over_at(dir: &Path, worker: &str, limit: u64) -> io::Result<File> {
    let current = path(dir, worker);
    match std::fs::metadata(&current) {
        Ok(found) if found.len() >= limit => {
            std::fs::rename(&current, dir.join(format!("{worker}.log.1")))?;
        }
        Ok(_) => {}
        Err(error) if error.kind() == io::ErrorKind::NotFound => {}
        Err(error) => return Err(error),
    }
    OpenOptions::new().create(true).append(true).open(current)
}

#[cfg(test)]
mod tests {
    use std::io::Write;

    use super::*;

    fn read(path: &Path) -> String {
        std::fs::read_to_string(path).expect("a log")
    }

    #[test]
    fn a_log_is_added_to_across_starts() {
        let dir = tempfile::tempdir().expect("temporary folder");
        writeln!(open(dir.path(), "image").expect("first start"), "first start").unwrap();
        writeln!(open(dir.path(), "image").expect("second start"), "second start").unwrap();
        assert_eq!(read(&path(dir.path(), "image")), "first start\nsecond start\n");
        assert!(!dir.path().join("image.log.1").exists());
    }

    #[test]
    fn a_long_log_is_turned_over_and_only_one_old_file_is_kept() {
        let dir = tempfile::tempdir().expect("temporary folder");
        let old = dir.path().join("rig.log.1");
        for run in ["first", "second", "third"] {
            let mut log = open_turning_over_at(dir.path(), "rig", 4).expect("a start");
            writeln!(log, "{run} run").unwrap();
        }
        assert_eq!(read(&path(dir.path(), "rig")), "third run\n");
        assert_eq!(read(&old), "second run\n");
        // The log of another worker is another file.
        assert!(!path(dir.path(), "image").exists());
    }
}
