//! Which job a new job is made from.
//!
//! A job that works on a file says so in its parameters, with the path of that file: the
//! picture of a 3D model, the latent of an export. Every file a job writes lives in the folder
//! of that job, `jobs/<id>/`, so the path alone tells which job made it. That is the whole
//! lineage rule, and it needs no knowledge of any task: a new kind of worker is linked to what
//! it builds on without a line of code here.

/// The folder of the data directory that holds one folder per job.
pub const JOBS_DIR: &str = "jobs";

/// The identifier of the job that wrote the file at `path`, when the path is one of a job's.
///
/// `path` is relative to the data directory, as artefacts are written in the protocol.
pub fn job_of_path(path: &str) -> Option<&str> {
    let inside = path.strip_prefix(JOBS_DIR)?.strip_prefix('/')?;
    let (id, file) = inside.split_once('/')?;
    let plain = !id.is_empty() && id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-');
    (plain && !file.is_empty()).then_some(id)
}

/// The job a new job is made from: the first of its parameters that names a file of a job.
///
/// `values` are the text parameters of the new job, in the order of their names, so that the
/// answer does not depend on how a client happened to write its request. A job given the files
/// of several jobs descends from the first; no task does that yet.
pub fn source_job<'a>(values: impl IntoIterator<Item = &'a str>) -> Option<&'a str> {
    values.into_iter().find_map(job_of_path)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_file_of_a_job_names_that_job() {
        assert_eq!(job_of_path("jobs/01a2/image.png"), Some("01a2"));
        assert_eq!(job_of_path("jobs/01a2/textures/base.png"), Some("01a2"));
    }

    #[test]
    fn other_texts_name_no_job() {
        for text in [
            "a blue teapot",
            "jobs",
            "jobs/",
            "jobs/01a2",
            "jobs/01a2/",
            "jobs//image.png",
            "/jobs/01a2/image.png",
            "uploads/01a2/image.png",
            "jobs/../glaise.db/x",
            "jobsx/01a2/image.png",
        ] {
            assert_eq!(job_of_path(text), None, "{text}");
        }
    }

    #[test]
    fn a_job_descends_from_the_first_parameter_that_names_one() {
        assert_eq!(source_job(["all_round", "jobs/b/latent.npz", "jobs/c/x.png"]), Some("b"));
        assert_eq!(source_job(["a prompt", "square"]), None);
        assert_eq!(source_job([]), None);
    }
}
