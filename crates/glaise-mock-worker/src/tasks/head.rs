//! The picture laid onto the head of a character only (ADR 0055): three jobs.
//!
//! - `shape.head_cut` cuts the head of a model and draws it alone from the picture's camera;
//! - `image.head` draws that drawing again, sharp;
//! - `shape.head_project` lays the redrawn head back onto the model.
//!
//! A step of a chain receives one file of its parent, so the jobs pass each other a bundle,
//! `head.json`, that names the other files. The real workers cut, draw and project; these keep
//! the mesh, write abstract drawings and tint the model, with the same files and facts.

use std::io;
use std::path::Path;

use serde::Deserialize;
use serde_json::{Map, Value, json};

use super::rig::write_file;
use super::shape::{VIEWS_FILE, cut_out_beside, keep_cut_out, views_svg};
use super::{Output, SimulatedFailure, Stage, default_seed, image, safe_relative};
use crate::{glb, rigged};

pub const CUT_TASK: &str = "shape.head_cut";
pub const PROJECT_TASK: &str = "shape.head_project";
pub const IMAGE_TASK: &str = "image.head";
/// The cut and the projection are code, declared as a model so that their memory is planned.
pub const MODEL: &str = "glaise-head";

pub const FORMAT: &str = "glaise3d.head/1";
const BUNDLE_FILE: &str = "head.json";
/// The drawing of the head is square, the size the real image worker redraws it at.
const SIDE: u32 = 768;
const NECK_SHARE: f64 = 0.85;

/// Parameters of `shape.head_cut`.
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CutParams {
    /// Path of the GLB to cut, relative to the data directory.
    source_model: String,
    pub simulate_failure: Option<SimulatedFailure>,
}

/// Parameters of `image.head` and of `shape.head_project`: the bundle of the job before.
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BundleParams {
    /// Path of the `head.json` of the job before, relative to the data directory.
    head: String,
    seed: Option<u32>,
    /// `image.head` only: how much of the drawing is drawn again (ADR 0055).
    strength: Option<f64>,
    /// `shape.head_project` only: the eyelids smoothed before the head is laid (ADR 0062).
    smooth_eyes: Option<bool>,
    pub simulate_failure: Option<SimulatedFailure>,
}

pub(super) fn existing(data_dir: &Path, name: &str, path: &str) -> Result<(), String> {
    let relative = safe_relative(path).map_err(|e| format!("`{name}`: {e}"))?;
    if data_dir.join(relative).is_file() {
        Ok(())
    } else {
        Err(format!("`{name}`: no file `{path}` in the data directory"))
    }
}

/// The bundle at `path`, checked: its format, and the files it names inside the data directory.
fn read_bundle(data_dir: &Path, path: &str) -> io::Result<Map<String, Value>> {
    let invalid = |message: String| io::Error::new(io::ErrorKind::InvalidData, message);
    let text = std::fs::read_to_string(data_dir.join(path))?;
    let Ok(Value::Object(bundle)) = serde_json::from_str::<Value>(&text) else {
        return Err(invalid(format!("`head`: `{path}` is not a JSON object")));
    };
    if bundle.get("format") != Some(&json!(FORMAT)) {
        return Err(invalid(format!("`head`: `{path}` is not a {FORMAT} bundle")));
    }
    for key in ["model", "render"] {
        let file = bundle.get(key).and_then(Value::as_str).unwrap_or_default();
        existing(data_dir, key, file).map_err(invalid)?;
    }
    Ok(bundle)
}

impl CutParams {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        existing(data_dir, "source_model", &params.source_model)?;
        // As the real worker: the camera of the picture is found with the cut-out kept beside
        // the model. A chain whose step before the head did not hand it on fails here too.
        if cut_out_beside(&data_dir.join(&params.source_model)).is_none() {
            return Err("`source_model`: no cut-out picture beside it, so the camera of the \
                        picture cannot be found"
                .into());
        }
        Ok(params)
    }

    pub fn write(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let (mesh, _) = rigged::read(&data_dir.join(&self.source_model))?;
        let faces = mesh.indices.len() / 3;
        let seed = default_seed(&self.source_model);
        let drawing = image::render("Head", SIDE, SIDE, u64::from(seed));
        let render = write_file(
            dir,
            output_dir,
            "head_render",
            "head.svg",
            "image/svg+xml",
            drawing.as_bytes(),
        )?;
        let head_faces = faces / 8;
        let cut = json!({"face_count": faces, "head_faces": head_faces});
        let cut = write_file(dir, output_dir, "head_cut", "head_cut.json", "application/json", &{
            serde_json::to_vec(&cut)?
        })?;
        let bundle = json!({
            "format": FORMAT,
            "model": self.source_model,
            "cut": cut.path,
            "render": render.path,
            "camera": [0.0, 0.1, 0.0, 0.9, 0.0, -0.4],
            "neck_y": NECK_SHARE,
        });
        let bundle = write_file(
            dir,
            output_dir,
            "head",
            BUNDLE_FILE,
            "application/json",
            &serde_json::to_vec(&bundle)?,
        )?;

        let mut metadata = Map::new();
        metadata.insert("source_model".into(), json!(self.source_model));
        metadata.insert("neck_share".into(), json!(NECK_SHARE));
        metadata.insert("head_face_count".into(), json!(head_faces));
        metadata.insert("face_count".into(), json!(faces));
        metadata.insert("moved_to_head".into(), json!(0));
        metadata.insert("moved_to_body".into(), json!(0));
        metadata.insert("seam_edge_count".into(), json!(64));
        metadata.insert("camera_iou".into(), json!(0.95));
        Ok(Output { artefacts: vec![bundle, render, cut], metadata })
    }
}

impl BundleParams {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        existing(data_dir, "head", &params.head)?;
        Ok(params)
    }

    /// `image.head`: the drawing drawn again, and the bundle passed on with its path.
    pub fn redraw(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let mut bundle = read_bundle(data_dir, &self.head)?;
        let seed = self.seed.unwrap_or_else(|| default_seed(&self.head));
        let drawing = image::render("Head, redrawn sharp", SIDE, SIDE, u64::from(seed));
        let picture = write_file(
            dir,
            output_dir,
            "head_picture",
            "head_picture.svg",
            "image/svg+xml",
            drawing.as_bytes(),
        )?;
        bundle.insert("picture".into(), json!(picture.path));
        let bundle = write_file(
            dir,
            output_dir,
            "head",
            BUNDLE_FILE,
            "application/json",
            &serde_json::to_vec(&bundle)?,
        )?;
        let mut metadata = Map::new();
        metadata.insert("seed".into(), json!(seed));
        metadata.insert("strength".into(), json!(self.strength.unwrap_or(0.985)));
        metadata.insert("width".into(), json!(SIDE));
        metadata.insert("height".into(), json!(SIDE));
        metadata.insert("prompt_sent".into(), json!("Turn this blurry 3D render into a sharp one"));
        Ok(Output { artefacts: vec![bundle, picture], metadata })
    }

    /// `shape.head_project`: the model again, its head tinted by the redrawn picture.
    pub fn project(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let bundle = read_bundle(data_dir, &self.head)?;
        let Some(picture) = bundle.get("picture").and_then(Value::as_str) else {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "`head`: the head was not redrawn yet (no `picture`)",
            ));
        };
        let source = bundle["model"].as_str().unwrap_or_default();
        let (mesh, _) = rigged::read(&data_dir.join(source))?;
        let colour = [0.86, 0.66, 0.55];
        let model = glb::encode(&mesh, [colour[0], colour[1], colour[2], 1.0]);
        let board = views_svg(colour);
        let mut artefacts = vec![
            write_file(dir, output_dir, "model", "model.glb", "model/gltf-binary", &model)?,
            write_file(dir, output_dir, "views", VIEWS_FILE, "image/svg+xml", board.as_bytes())?,
        ];
        if let Some(cut_out) = cut_out_beside(&data_dir.join(source)) {
            artefacts.push(keep_cut_out(&cut_out, dir, output_dir)?);
        }
        let faces = mesh.indices.len() / 3;
        let mut metadata = Map::new();
        metadata.insert("source_model".into(), json!(source));
        metadata.insert("head_picture".into(), json!(picture));
        metadata.insert("face_count".into(), json!(faces));
        metadata.insert("head_texel_count".into(), json!(faces * 40));
        metadata.insert("texture_size".into(), json!(2048));
        metadata.insert("reprojection".into(), json!({"accepted": true}));
        // The mesh is kept as it is here; the facts are those of the real worker.
        let eyes = if self.smooth_eyes == Some(false) {
            json!({"smoothed": false, "skipped": "turned_off"})
        } else {
            json!({"smoothed": true, "eyes": 2, "vertices": faces / 50, "passes": 24,
                   "largest_move": 0.0012, "score": 0.93})
        };
        metadata.insert("eyes".into(), eyes);
        Ok(Output { artefacts, metadata })
    }
}

pub fn cut_stages() -> Vec<Stage> {
    vec![
        Stage { name: "cutting", label: "Cutting the head", steps: 0, millis: 1500 },
        Stage { name: "drawing", label: "Drawing the head", steps: 0, millis: 500 },
    ]
}

pub fn project_stages() -> Vec<Stage> {
    vec![
        Stage {
            name: "projecting",
            label: "Laying the redrawn head onto the model",
            steps: 0,
            millis: 1500,
        },
        Stage { name: "writing", label: "Writing the model", steps: 0, millis: 500 },
    ]
}

fn failure() -> Value {
    json!({
        "description": "Mock worker only: make the job fail halfway with this error code.",
        "type": "string",
        "enum": ["out_of_memory", "internal"]
    })
}

pub fn cut_schema() -> Value {
    json!({
        "type": "object",
        "required": ["source_model"],
        "additionalProperties": false,
        "properties": {
            "source_model": {
                "description": "Path of the character to cut (a GLB artefact), relative to the data directory. The cut-out source picture is read beside it.",
                "type": "string",
                "minLength": 1
            },
            "simulate_failure": failure()
        }
    })
}

/// The schema of `image.head` (with a seed) or of `shape.head_project`.
pub fn bundle_schema(with_seed: bool) -> Value {
    let mut schema = json!({
        "type": "object",
        "required": ["head"],
        "additionalProperties": false,
        "properties": {
            "head": {
                "description": "Path of the `head.json` bundle of the job before, relative to the data directory.",
                "type": "string",
                "minLength": 1
            },
            "simulate_failure": failure()
        }
    });
    if with_seed {
        schema["properties"]["seed"] =
            json!({"type": "integer", "minimum": 0, "maximum": u32::MAX});
        schema["properties"]["strength"] = json!({
            "description": "How much of the drawing of the head is drawn again, from 0.5 to 1.",
            "type": "number",
            "minimum": 0.5,
            "maximum": 1.0,
            "default": 0.985
        });
    } else {
        schema["properties"]["smooth_eyes"] = json!({
            "description": "Smooth the relief of the eyelids where the redrawn picture shows the eyes, before the picture is laid (ADR 0062).",
            "type": "boolean",
            "default": true
        });
    }
    schema
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::tasks::TaskParams;

    fn data_dir() -> tempfile::TempDir {
        let dir = tempfile::tempdir().unwrap();
        let mesh = super::super::shape::vase(3);
        std::fs::write(dir.path().join("model.glb"), glb::encode(&mesh, [0.5, 0.5, 0.5, 1.0]))
            .unwrap();
        std::fs::write(dir.path().join("cut_out.png"), b"cut-out").unwrap();
        dir
    }

    fn run(dir: &Path, task: &str, params: Value, output: &str) -> Output {
        let params = TaskParams::parse(task, &params, dir, None).unwrap();
        params.write_outputs(dir, Path::new(output)).unwrap()
    }

    #[test]
    fn the_three_jobs_pass_the_bundle_on_and_end_with_a_model() {
        let dir = data_dir();
        let cut = run(dir.path(), CUT_TASK, json!({"source_model": "model.glb"}), "jobs/cut");
        let roles: Vec<_> = cut.artefacts.iter().map(|a| a.role.as_str()).collect();
        assert_eq!(roles, ["head", "head_render", "head_cut"]);
        assert_eq!(cut.metadata["neck_share"], NECK_SHARE);

        let bundle = &cut.artefacts[0].path;
        let redrawn = run(dir.path(), IMAGE_TASK, json!({"head": bundle, "seed": 3}), "jobs/img");
        let roles: Vec<_> = redrawn.artefacts.iter().map(|a| a.role.as_str()).collect();
        assert_eq!(roles, ["head", "head_picture"]);
        let passed: Value = serde_json::from_slice(
            &std::fs::read(dir.path().join(&redrawn.artefacts[0].path)).unwrap(),
        )
        .unwrap();
        assert_eq!(passed["picture"], json!(redrawn.artefacts[1].path));
        assert_eq!(passed["model"], "model.glb");

        let bundle = &redrawn.artefacts[0].path;
        let projected = run(dir.path(), PROJECT_TASK, json!({"head": bundle}), "jobs/proj");
        let roles: Vec<_> = projected.artefacts.iter().map(|a| a.role.as_str()).collect();
        assert_eq!(roles, ["model", "views", "cut_out"]);
        // The cut-out follows the model: a step after the head finds it beside the new one.
        assert_eq!(std::fs::read(dir.path().join("jobs/proj/cut_out.png")).unwrap(), b"cut-out");
        let (mesh, _) = rigged::read(&dir.path().join("jobs/proj/model.glb")).unwrap();
        let (source, _) = rigged::read(&dir.path().join("model.glb")).unwrap();
        assert_eq!(mesh.indices.len(), source.indices.len()); // the mesh never changes
        assert_eq!(projected.metadata["source_model"], "model.glb");
        assert_eq!(projected.metadata["eyes"]["smoothed"], true);

        let request = json!({"head": bundle, "smooth_eyes": false});
        let kept = run(dir.path(), PROJECT_TASK, request, "jobs/kept");
        assert_eq!(kept.metadata["eyes"], json!({"smoothed": false, "skipped": "turned_off"}));
    }

    #[test]
    fn a_head_not_yet_redrawn_cannot_be_projected() {
        let dir = data_dir();
        let cut = run(dir.path(), CUT_TASK, json!({"source_model": "model.glb"}), "jobs/cut");
        let params = TaskParams::parse(
            PROJECT_TASK,
            &json!({"head": cut.artefacts[0].path}),
            dir.path(),
            None,
        )
        .unwrap();
        let error = params.write_outputs(dir.path(), Path::new("jobs/proj")).err().unwrap();
        assert!(error.to_string().contains("not redrawn"), "{error}");
    }

    #[test]
    fn a_model_without_its_cut_out_cannot_be_cut() {
        let dir = data_dir();
        std::fs::remove_file(dir.path().join("cut_out.png")).unwrap();
        let request = json!({"source_model": "model.glb"});
        let error = TaskParams::parse(CUT_TASK, &request, dir.path(), None).unwrap_err();
        assert!(error.contains("`source_model`") && error.contains("cut-out"), "{error}");
    }

    #[test]
    fn parse_refuses_a_missing_or_escaping_path_and_unknown_fields() {
        let dir = data_dir();
        for (task, request) in [
            (CUT_TASK, json!({"source_model": "../model.glb"})),
            (CUT_TASK, json!({"source_model": "missing.glb"})),
            (IMAGE_TASK, json!({"head": "/etc/passwd"})),
            (PROJECT_TASK, json!({"head": "missing.json"})),
            (PROJECT_TASK, json!({"head": "model.glb", "picture": "x"})),
        ] {
            assert!(TaskParams::parse(task, &request, dir.path(), None).is_err(), "{request}");
        }
    }

    #[test]
    fn the_tasks_are_advertised_with_the_head_model_and_the_image_choices() {
        use crate::profile::{Profile, ProfileKind};
        let shape = Profile::new(ProfileKind::Shape);
        for name in [CUT_TASK, PROJECT_TASK] {
            let task = shape.manifest.tasks.iter().find(|t| t.name == name).unwrap();
            assert_eq!(task.model.as_deref(), Some(MODEL));
            assert!(task.models.is_empty(), "one model: nothing to choose");
        }
        let model = shape.model(Some(MODEL)).unwrap();
        assert_eq!(model.role.as_deref(), Some("head"));
        assert_eq!(model.download_mb, None);
        let image = Profile::new(ProfileKind::Image);
        let task = image.manifest.tasks.iter().find(|t| t.name == IMAGE_TASK).unwrap();
        assert_eq!(task.params_schema["required"], json!(["head"]));
        assert!(task.models.len() > 1, "the image models a user can choose from");
    }
}
