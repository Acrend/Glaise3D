//! Model selection from a task manifest and the parameters of a job.

use glaise_protocol::worker::TaskDescriptor;
use serde_json::Value;

/// Read a model choice while preserving parameters declared as inputs by older workers.
pub fn model_param<'a>(task: &TaskDescriptor, params: &'a Value) -> Option<&'a Value> {
    let value = params.get("model")?;
    if task.name == "rig.generate" {
        if params.get("source_model").is_some() {
            return Some(value);
        }
        // Existing rig jobs put the input GLB path in `model`.
        if is_rig_source(value) {
            return None;
        }
    }
    if task.models.is_empty() && task.params_schema["properties"].get("model").is_some() {
        return None;
    }
    Some(value)
}

pub(crate) fn is_rig_source(value: &Value) -> bool {
    value.as_str().is_some_and(|path| {
        path.contains('/')
            || std::path::Path::new(path)
                .extension()
                .is_some_and(|ext| ext.eq_ignore_ascii_case("glb"))
    })
}

/// Resolve the requested model or the task default. An explicit choice must be a listed id.
pub fn select_model<'a>(
    task: &'a TaskDescriptor,
    requested: Option<&'a Value>,
) -> Result<Option<&'a str>, InvalidModel> {
    let default = task.model.as_deref();
    let Some(value) = requested else {
        return Ok(default);
    };
    let offered = task.models.iter().map(String::as_str);
    if let Some(id) = value.as_str()
        && (Some(id) == default || offered.clone().any(|model| model == id))
    {
        return Ok(Some(id));
    }
    let ids = offered.chain(default.filter(|id| !task.models.iter().any(|m| m == id)));
    let ids = ids.collect::<Vec<_>>().join(", ");
    Err(InvalidModel {
        requested: value.clone(),
        offered: if ids.is_empty() { "none".into() } else { ids },
    })
}

#[derive(Debug, PartialEq, Eq, thiserror::Error)]
#[error("invalid `model` {requested}; models on offer: {offered}")]
pub struct InvalidModel {
    requested: Value,
    offered: String,
}

#[cfg(test)]
mod tests {
    use super::*;
    use glaise_protocol::common::Lane;
    use serde_json::json;

    fn task(default: Option<&str>, models: &[&str]) -> TaskDescriptor {
        TaskDescriptor {
            name: "image.generate".into(),
            title: "Generate an image".into(),
            lane: Lane::Gpu,
            model: default.map(str::to_owned),
            models: models.iter().map(|id| (*id).into()).collect(),
            params_schema: json!({}),
            starts_creation: false,
        }
    }

    #[test]
    fn uses_the_default_or_a_listed_choice() {
        let task = task(Some("base"), &["light", "other"]);
        assert_eq!(select_model(&task, None), Ok(Some("base")));
        assert_eq!(select_model(&task, Some(&json!("base"))), Ok(Some("base")));
        assert_eq!(select_model(&task, Some(&json!("light"))), Ok(Some("light")));
        for bad in [json!("unknown"), json!(42), Value::Null] {
            let error = select_model(&task, Some(&bad)).unwrap_err();
            assert_eq!(error.offered, "light, other, base");
        }
    }

    #[test]
    fn supports_tasks_with_one_model_or_none() {
        let legacy = task(Some("base"), &[]);
        assert_eq!(select_model(&legacy, Some(&json!("base"))), Ok(Some("base")));
        assert!(select_model(&legacy, Some(&json!("other"))).is_err());
        let cpu = task(None, &[]);
        assert_eq!(select_model(&cpu, None), Ok(None));
        assert_eq!(select_model(&cpu, Some(&json!("base"))).unwrap_err().offered, "none");
    }

    #[test]
    fn supports_legacy_rig_input_and_a_rigger_chosen_with_a_source() {
        let mut rig = task(Some("skintokens"), &["skintokens", "unirig"]);
        rig.name = "rig.generate".into();
        let legacy = json!({"model": "jobs/root/model.glb"});
        let chosen = json!({"model": "unirig", "source_model": "jobs/root/model.glb"});
        assert_eq!(select_model(&rig, model_param(&rig, &legacy)), Ok(Some("skintokens")));
        assert_eq!(select_model(&rig, model_param(&rig, &chosen)), Ok(Some("unirig")));
    }
}
