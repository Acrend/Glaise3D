//! Markers stand in for the simulated model files across worker restarts.

use std::io;
use std::path::{Path, PathBuf};

use crate::tasks::animation;

fn marker(data_dir: &Path, model: &str) -> PathBuf {
    let name =
        if model == animation::MODEL { model.to_owned() } else { format!("{model}.deleted") };
    data_dir.join("models/simulated").join(name)
}

pub(crate) fn complete(data_dir: &Path, model: &str) -> bool {
    marker(data_dir, model).is_file() == (model == animation::MODEL)
}

pub(crate) fn set_complete(data_dir: &Path, model: &str, complete: bool) -> io::Result<()> {
    let path = marker(data_dir, model);
    if complete == (model == animation::MODEL) {
        std::fs::create_dir_all(data_dir.join("models/simulated"))?;
        std::fs::write(path, b"")
    } else {
        match std::fs::remove_file(path) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
            result => result,
        }
    }
}
