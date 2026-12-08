//! Markers stand in for the simulated model files across worker restarts.
//!
//! Most models start on the machine, and their marker, when present, says the files were
//! deleted. A model whose licence forbids commercial use starts absent, and its marker says
//! the files were downloaded: the user has to accept the licence first. nvdiffrast is one of
//! them: the real worker downloads its wheel from the Models window (ADR 0057).

use std::io;
use std::path::{Path, PathBuf};

use crate::tasks::{animation, repaint, shape};

/// The models that are not on the machine until the user downloads them.
pub(crate) fn starts_absent(model: &str) -> bool {
    [animation::MODEL, repaint::MODEL, shape::NVDIFFRAST].contains(&model)
}

fn marker(data_dir: &Path, model: &str) -> PathBuf {
    let name = if starts_absent(model) { model.to_owned() } else { format!("{model}.deleted") };
    data_dir.join("models/simulated").join(name)
}

pub(crate) fn complete(data_dir: &Path, model: &str) -> bool {
    marker(data_dir, model).is_file() == starts_absent(model)
}

pub(crate) fn set_complete(data_dir: &Path, model: &str, complete: bool) -> io::Result<()> {
    let path = marker(data_dir, model);
    if complete == starts_absent(model) {
        std::fs::create_dir_all(data_dir.join("models/simulated"))?;
        std::fs::write(path, b"")
    } else {
        match std::fs::remove_file(path) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
            result => result,
        }
    }
}
