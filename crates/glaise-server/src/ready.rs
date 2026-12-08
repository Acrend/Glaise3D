//! The file in which the control plane says that it listens, and where.
//!
//! A program that starts the control plane, as the desktop application does, has to know when
//! the interface can be loaded, and at which address. Asking the port is no answer: another
//! Glaise3D may be the one that listens there. So the control plane says it itself, in a file
//! whose path that program chose (`glaise serve --ready-file <path>`), as one line of JSON:
//!
//! ```json
//! {"listen":"127.0.0.1:7900","pid":4242}
//! ```
//!
//! - The file appears once the address is bound, and whole: it is written beside its place,
//!   then moved there.
//! - `listen` is the address really bound, so the port may be left to the system
//!   (`--listen 127.0.0.1:0`).
//! - `pid` is the process of the control plane. The program that started it can tell this file
//!   from one that a control plane which was killed left behind.
//! - The file is removed when the control plane ends, unless it was killed.

use std::ffi::OsString;
use std::net::SocketAddr;
use std::path::{Path, PathBuf};

use anyhow::Context;
use serde::{Deserialize, Serialize};

/// What the file holds.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct Ready {
    /// The address the control plane listens on.
    pub listen: SocketAddr,
    /// The process identifier of the control plane.
    pub pid: u32,
}

/// The ready file of this control plane. Dropping the value removes the file.
#[derive(Debug)]
pub struct ReadyFile {
    path: PathBuf,
}

impl ReadyFile {
    /// Writes at `path` that this process listens on `listen`, replacing a file left there.
    pub fn write(path: &Path, listen: SocketAddr) -> anyhow::Result<Self> {
        let mut line = serde_json::to_string(&Ready { listen, pid: std::process::id() })?;
        line.push('\n');
        // Never half a file under the awaited name: a reader that sees it can read it.
        let mut beside = OsString::from(path);
        beside.push(".tmp");
        std::fs::write(&beside, line)
            .and_then(|()| std::fs::rename(&beside, path))
            .with_context(|| format!("the ready file {} cannot be written", path.display()))?;
        Ok(Self { path: path.to_owned() })
    }
}

impl Drop for ReadyFile {
    fn drop(&mut self) {
        // A file that cannot be removed is told from a live one by its `pid`.
        let _ = std::fs::remove_file(&self.path);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn somewhere() -> SocketAddr {
        SocketAddr::from(([127, 0, 0, 1], 7900))
    }

    #[test]
    fn the_file_says_where_this_process_listens_and_is_removed_with_it() {
        let dir = tempfile::tempdir().expect("a temporary directory");
        let path = dir.path().join("ready.json");
        // A file left by a control plane that was killed is replaced.
        std::fs::write(&path, "left behind").expect("a file left behind");

        let file = ReadyFile::write(&path, somewhere()).expect("write the ready file");
        let text = std::fs::read_to_string(&path).expect("read it back");
        assert_eq!(
            text,
            format!("{{\"listen\":\"127.0.0.1:7900\",\"pid\":{}}}\n", std::process::id())
        );
        let read: Ready = serde_json::from_str(&text).expect("the same type reads it");
        assert_eq!(read, Ready { listen: somewhere(), pid: std::process::id() });
        // Nothing else is left in the directory while it exists.
        assert_eq!(std::fs::read_dir(dir.path()).expect("list").count(), 1);

        drop(file);
        assert!(!path.exists());
    }

    #[test]
    fn a_file_that_cannot_be_written_is_an_error_that_names_it() {
        let dir = tempfile::tempdir().expect("a temporary directory");
        let path = dir.path().join("missing").join("ready.json");
        let error = ReadyFile::write(&path, somewhere()).expect_err("no such directory");
        assert!(error.to_string().contains("ready.json"), "{error}");
    }
}
