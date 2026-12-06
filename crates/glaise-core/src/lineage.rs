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

/// Where a new job stands among the others.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Link {
    /// The job it is made from, when it continues that job's creation.
    pub parent: Option<String>,
    /// The creation it belongs to.
    pub creation: String,
    /// The job it is made from, when it starts a creation of its own all the same.
    pub source: Option<String>,
}

/// A job that was given a file of another job, as the store knows it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct MadeFrom<'a> {
    pub job: &'a str,
    pub creation: &'a str,
}

/// Links a new job. Given no file of a job, it starts a creation. Given one, it continues the
/// creation of that job, unless its task `starts_creation`: a picture redrawn from another is
/// a new entry of the library, and deleting the first must not delete the second.
pub fn link(id: &str, made_from: Option<MadeFrom<'_>>, starts_creation: bool) -> Link {
    match made_from {
        Some(from) if !starts_creation => Link {
            parent: Some(from.job.to_string()),
            creation: from.creation.to_string(),
            source: None,
        },
        from => Link {
            parent: None,
            creation: id.to_string(),
            source: from.map(|from| from.job.to_string()),
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_job_given_no_file_starts_a_creation() {
        for starts_creation in [false, true] {
            let alone = link("new", None, starts_creation);
            assert_eq!(alone, Link { parent: None, creation: "new".into(), source: None });
        }
    }

    #[test]
    fn a_job_given_a_file_continues_that_creation() {
        let from = MadeFrom { job: "model", creation: "picture" };
        let linked = link("rig", Some(from), false);
        let expected =
            Link { parent: Some("model".into()), creation: "picture".into(), source: None };
        assert_eq!(linked, expected);
    }

    #[test]
    fn a_task_that_starts_a_creation_keeps_only_a_source() {
        let from = MadeFrom { job: "picture", creation: "picture" };
        let linked = link("edit", Some(from), true);
        let expected =
            Link { parent: None, creation: "edit".into(), source: Some("picture".into()) };
        assert_eq!(linked, expected);
    }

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
