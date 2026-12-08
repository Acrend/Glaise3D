//! Which job a new job is made from.
//!
//! A job that works on a file says so in its parameters, with the path of that file: the
//! picture of a 3D model, the latent of an export. Every file a job writes lives in the folder
//! of that job, `jobs/<id>/`, so the path alone tells which job made it. That is the whole
//! lineage rule, and it needs no knowledge of any task: a new kind of worker is linked to what
//! it builds on without a line of code here.

use glaise_protocol::api::Step;

/// The folder of the data directory that holds one folder per job.
pub const JOBS_DIR: &str = "jobs";

/// The identifier of the job that wrote the file at `path`, when the path is one of a job's.
///
/// `path` is relative to the data directory, as artefacts are written in the protocol. A worker
/// reads it as the system resolves it, so `./jobs/a/x.png` and `jobs/b/../a/x.png` are files of
/// `a` too; a path that is absolute or leaves the data directory is refused by the worker, and
/// names no job here either.
pub fn job_of_path(path: &str) -> Option<&str> {
    if path.starts_with('/') {
        return None;
    }
    let mut parts = Vec::new();
    for part in path.split('/') {
        match part {
            "" | "." => {}
            ".." => {
                parts.pop()?;
            }
            part => parts.push(part),
        }
    }
    let [JOBS_DIR, id, _file, ..] = parts.as_slice() else { return None };
    let plain = !id.is_empty() && id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-');
    plain.then_some(*id)
}

/// The job a new job is made from: the first of its parameters that names a file of a job.
///
/// `values` are the text parameters of the new job, in the order of their names, so that the
/// answer does not depend on how a client happened to write its request. A job given the files
/// of several jobs descends from the first; no task does that yet.
pub fn source_job<'a>(values: impl IntoIterator<Item = &'a str>) -> Option<&'a str> {
    values.into_iter().find_map(job_of_path)
}

/// Every job whose files `params` name, at any depth (a list of pieces, for example): the job
/// that has these parameters reads those files when it runs.
pub fn jobs_read(params: &serde_json::Value) -> Vec<&str> {
    use serde_json::Value;
    match params {
        Value::String(text) => job_of_path(text).into_iter().collect(),
        Value::Array(values) => values.iter().flat_map(jobs_read).collect(),
        Value::Object(fields) => fields.values().flat_map(jobs_read).collect(),
        _ => Vec::new(),
    }
}

/// Every job whose files the steps of a chain name in their own parameters, at any depth: the
/// jobs of those steps will read them once they are created. The parameters a step receives its
/// files in are left out: the chain writes them with files of the job before.
pub fn jobs_read_by_steps(steps: &[Step]) -> Vec<&str> {
    steps
        .iter()
        .flat_map(|step| {
            let fed = |name: &String| {
                *name == step.param || step.files.iter().any(|file| file.param == *name)
            };
            let own: Vec<&str> = match step.params.as_object() {
                Some(fields) => fields
                    .iter()
                    .filter(|(name, _)| !fed(name))
                    .flat_map(|(_, value)| jobs_read(value))
                    .collect(),
                None => jobs_read(&step.params),
            };
            own.into_iter().chain(jobs_read_by_steps(&step.then))
        })
        .collect()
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
    fn every_file_of_a_job_named_at_any_depth_is_read() {
        let params = serde_json::json!({
            "image": "jobs/picture/image.png",
            "instruction": "no hat, see jobs/notes",
            "pieces": [{ "model": "jobs/head/model.glb" }, { "model": "jobs/body/model.glb" }],
            "steps": 8,
        });
        let mut read = jobs_read(&params);
        read.sort_unstable();
        assert_eq!(read, ["body", "head", "picture"]);
        assert!(jobs_read(&serde_json::json!({ "prompt": "a teapot" })).is_empty());
    }

    #[test]
    fn a_path_names_the_job_the_worker_would_read_from() {
        assert_eq!(job_of_path("./jobs/01a2/image.png"), Some("01a2"));
        assert_eq!(job_of_path("jobs/./01a2//image.png"), Some("01a2"));
        assert_eq!(job_of_path("jobs/other/../01a2/image.png"), Some("01a2"));
        assert_eq!(job_of_path("../jobs/01a2/image.png"), None, "outside the data directory");
        assert_eq!(job_of_path("jobs/01a2/x/../.."), None, "no file");
    }

    #[test]
    fn the_steps_of_a_chain_read_what_they_name_but_not_the_file_they_are_given() {
        let review = Step {
            task: "model.review".into(),
            params: serde_json::json!({ "reference": "jobs/picture/image.png",
                                        "model": "jobs/old/model.glb" }),
            param: "model".into(),
            role: "model".into(),
            files: Vec::new(),
            then: Vec::new(),
        };
        let shape = Step {
            task: "shape.generate".into(),
            params: serde_json::json!({ "steps": 8 }),
            param: "image".into(),
            role: "image".into(),
            files: Vec::new(),
            then: vec![review],
        };
        assert_eq!(jobs_read_by_steps(&[shape]), ["picture"]);
    }

    #[test]
    fn a_job_descends_from_the_first_parameter_that_names_one() {
        assert_eq!(source_job(["all_round", "jobs/b/latent.npz", "jobs/c/x.png"]), Some("b"));
        assert_eq!(source_job(["a prompt", "square"]), None);
        assert_eq!(source_job([]), None);
    }
}
