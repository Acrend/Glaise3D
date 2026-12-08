//! What follows a job that succeeded.
//!
//! A job may be created with steps: jobs to create when it succeeds, each given one or more of
//! its files (see [`Step`]). A step names the role of each file it wants and the parameter
//! that receives it. An old rig step may bind its GLB under the name now used to choose a model.

use glaise_protocol::api::Step;
#[cfg(test)]
use glaise_protocol::api::StepFile;
use glaise_protocol::common::TaskResult;
use serde_json::Value;

use crate::model::is_rig_source;

/// How many steps a job may carry, counting the steps of its steps: far more than a picture,
/// its model, its rig and a set of clips, and small enough that a request cannot fill the queue.
pub const MAX_STEPS: usize = 32;

/// Why a request to create a job with steps is refused.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum PlanError {
    #[error("at most {MAX_STEPS} steps may follow a job, {0} were given")]
    TooLong(usize),
    #[error("the parameters of the step {0:?} must be an object")]
    ParamsNotObject(String),
    #[error("the step {0:?} must name the parameter and the role of the file it is given")]
    Unfed(String),
}

/// Every step of a plan, the steps of its steps included, parents first.
pub fn all_steps(steps: &[Step]) -> Vec<&Step> {
    let mut found = Vec::new();
    let mut waiting: Vec<&Step> = steps.iter().rev().collect();
    while let Some(step) = waiting.pop() {
        found.push(step);
        waiting.extend(step.then.iter().rev());
    }
    found
}

/// Checks what can be checked before anything runs.
pub fn check_plan(steps: &[Step]) -> Result<(), PlanError> {
    let all = all_steps(steps);
    if all.len() > MAX_STEPS {
        return Err(PlanError::TooLong(all.len()));
    }
    for step in all {
        if !step.params.is_object() {
            return Err(PlanError::ParamsNotObject(step.task.clone()));
        }
        let bindings = std::iter::once((&step.param, &step.role))
            .chain(step.files.iter().map(|file| (&file.param, &file.role)));
        for (param, role) in bindings {
            if param.is_empty() || role.is_empty() {
                return Err(PlanError::Unfed(step.task.clone()));
            }
        }
    }
    Ok(())
}

/// A job to create now that the job before it has succeeded.
#[derive(Debug, Clone, PartialEq)]
pub struct Follower {
    pub task: String,
    /// The parameters of the step, with the files it asked for unless `missing` says otherwise.
    pub params: Value,
    pub then: Vec<Step>,
    /// The first role the step asked for that the finished job has no file of: such a job can
    /// only be recorded as failed, and this is the reason.
    pub missing: Option<String>,
}

/// The jobs that follow a job that succeeded with `result`, in the order of its steps.
pub fn followers(result: Option<&TaskResult>, steps: &[Step]) -> Vec<Follower> {
    steps
        .iter()
        .map(|step| {
            let file_of = |role: &str| {
                result
                    .into_iter()
                    .flat_map(|result| &result.artefacts)
                    .find(|artefact| artefact.role == role)
            };
            let mut params = step.params.clone();
            // The old rig binding used `model` for the file. Keep an explicit rigger choice.
            let param = if step.task == "rig.generate"
                && step.param == "model"
                && params.get("model").is_some_and(|value| !is_rig_source(value))
            {
                "source_model"
            } else {
                &step.param
            };
            let bindings = std::iter::once((param, &step.role))
                .chain(step.files.iter().map(|file| (file.param.as_str(), &file.role)));
            let mut missing = None;
            for (param, role) in bindings {
                match (file_of(role), params.as_object_mut()) {
                    (Some(file), Some(named)) => {
                        named.insert(param.into(), Value::String(file.path.clone()));
                    }
                    (None, _) => {
                        missing.get_or_insert_with(|| role.clone());
                    }
                    (Some(_), None) => {}
                }
            }
            Follower { task: step.task.clone(), params, then: step.then.clone(), missing }
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use glaise_protocol::common::Artefact;
    use serde_json::json;

    use super::*;

    fn step(task: &str, param: &str, role: &str, then: Vec<Step>) -> Step {
        Step {
            task: task.to_string(),
            params: json!({ "tries": 1 }),
            param: param.to_string(),
            role: role.to_string(),
            files: Vec::new(),
            then,
        }
    }

    fn result_with(role: &str, path: &str) -> TaskResult {
        TaskResult {
            artefacts: vec![Artefact {
                role: role.to_string(),
                path: path.to_string(),
                media_type: "application/octet-stream".to_string(),
                bytes: 1,
            }],
            ..TaskResult::default()
        }
    }

    #[test]
    fn a_step_is_given_the_file_of_the_role_it_names() {
        let clips = vec![step("animation.generate", "rig", "rig", vec![])];
        let steps = vec![step("rig.generate", "model", "model", clips.clone())];
        let result = result_with("model", "jobs/a/model.glb");

        let next = followers(Some(&result), &steps);

        assert_eq!(next.len(), 1);
        assert_eq!(next[0].task, "rig.generate");
        assert_eq!(next[0].params, json!({ "tries": 1, "model": "jobs/a/model.glb" }));
        assert_eq!(next[0].then, clips);
        assert_eq!(next[0].missing, None);
    }

    #[test]
    fn a_step_whose_file_is_missing_is_reported_not_dropped() {
        let steps = vec![step("rig.generate", "model", "model", vec![])];

        for result in [None, Some(result_with("image", "jobs/a/image.png"))] {
            let next = followers(result.as_ref(), &steps);
            assert_eq!(next.len(), 1);
            assert_eq!(next[0].missing.as_deref(), Some("model"));
            assert_eq!(next[0].params, json!({ "tries": 1 }));
        }
    }

    #[test]
    fn every_step_follows_in_the_order_given() {
        let steps = vec![
            step("animation.generate", "rig", "rig", vec![]),
            step("animation.other", "rig", "rig", vec![]),
        ];
        let next = followers(Some(&result_with("rig", "jobs/r/rig.glb")), &steps);
        let tasks: Vec<&str> = next.iter().map(|follower| follower.task.as_str()).collect();
        assert_eq!(tasks, ["animation.generate", "animation.other"]);
    }

    #[test]
    fn all_steps_counts_the_steps_of_steps_parents_first() {
        let steps = vec![
            step("a", "x", "x", vec![step("b", "x", "x", vec![step("c", "x", "x", vec![])])]),
            step("d", "x", "x", vec![]),
        ];
        let tasks: Vec<&str> = all_steps(&steps).iter().map(|step| step.task.as_str()).collect();
        assert_eq!(tasks, ["a", "b", "c", "d"]);
    }

    #[test]
    fn a_plan_is_refused_when_too_long_or_misbuilt() {
        assert_eq!(check_plan(&[]), Ok(()));
        assert_eq!(check_plan(&[step("a", "x", "x", vec![])]), Ok(()));

        let many: Vec<Step> = (0..=MAX_STEPS).map(|_| step("a", "x", "x", vec![])).collect();
        assert_eq!(check_plan(&many), Err(PlanError::TooLong(MAX_STEPS + 1)));

        let mut listed = step("a", "x", "x", vec![]);
        listed.params = json!(["not", "an", "object"]);
        assert_eq!(check_plan(&[listed]), Err(PlanError::ParamsNotObject("a".to_string())));

        assert_eq!(
            check_plan(&[step("a", "", "x", vec![])]),
            Err(PlanError::Unfed("a".to_string()))
        );
        assert_eq!(
            check_plan(&[step("a", "x", "", vec![])]),
            Err(PlanError::Unfed("a".to_string()))
        );
        let mut half_fed = step("a", "x", "x", vec![]);
        half_fed.files = vec![StepFile { param: "y".into(), role: String::new() }];
        assert_eq!(check_plan(&[half_fed]), Err(PlanError::Unfed("a".to_string())));
    }

    #[test]
    fn a_step_may_be_given_several_files_of_the_job_before() {
        let mut repaint = step("shape.repaint", "source_model", "model", vec![]);
        repaint.files = vec![StepFile { param: "source_picture".into(), role: "cut_out".into() }];
        let mut result = result_with("model", "jobs/a/model.glb");
        result.artefacts.extend(result_with("cut_out", "jobs/a/cut_out.png").artefacts);

        let next = followers(Some(&result), std::slice::from_ref(&repaint));
        assert_eq!(next[0].missing, None);
        assert_eq!(
            next[0].params,
            json!({
                "tries": 1,
                "source_model": "jobs/a/model.glb",
                "source_picture": "jobs/a/cut_out.png"
            })
        );

        // The first file that is missing is the reason the step stops.
        let next = followers(Some(&result_with("model", "jobs/a/model.glb")), &[repaint]);
        assert_eq!(next[0].missing.as_deref(), Some("cut_out"));
    }
}
