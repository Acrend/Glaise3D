//! `shape.project`: projects the source picture onto a finished model, with no painter.
//!
//! The real worker finds the camera of the picture and copies its pixels onto the texels it
//! sees squarely: what a generation does while it bakes, as a step of its own (ADR 0060). Here
//! the mesh of the source GLB is kept and written again in a colour that the picture's path
//! picks, next to a board of views and the cut-out handed on to the step after.

use std::io;
use std::path::Path;

use glaise_protocol::common::ErrorInfo;
use serde::Deserialize;
use serde_json::{Map, Value, json};

use super::rig::write_file;
use super::shape::{
    VIEWS_FILE, check_rasteriser, default_rasteriser, keep_cut_out, rasteriser_refusal,
    rasteriser_schema, views_svg,
};
use super::{Output, Rng, SimulatedFailure, Stage, default_seed, hsl_to_rgb, safe_relative};
use crate::{glb, rigged};

pub const TASK: &str = "shape.project";
/// The projection is code, declared as a model so that its memory is planned.
pub const MODEL: &str = "glaise-projection";

const TEXTURE_SIZE: u32 = 2048;

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Params {
    /// Path of the GLB to project the picture onto, relative to the data directory.
    source_model: String,
    /// Path of the picture the model was made from, relative to the data directory.
    source_picture: String,
    #[serde(default = "default_rasteriser")]
    rasteriser: String,
    pub simulate_failure: Option<SimulatedFailure>,
}

impl Params {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        check_rasteriser(&params.rasteriser)?;
        for (name, path) in
            [("source_model", &params.source_model), ("source_picture", &params.source_picture)]
        {
            let relative = safe_relative(path).map_err(|e| format!("`{name}`: {e}"))?;
            if !data_dir.join(relative).is_file() {
                return Err(format!("`{name}`: no file `{path}` in the data directory"));
            }
        }
        Ok(params)
    }

    /// The reason not to start at all: nvdiffrast is asked for before it was downloaded.
    pub fn refusal(&self, data_dir: &Path) -> Option<ErrorInfo> {
        rasteriser_refusal(data_dir, &self.rasteriser)
    }

    pub fn write(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let (mesh, _) = rigged::read(&data_dir.join(&self.source_model))?;
        let mut rng = Rng::new(u64::from(default_seed(&self.source_picture)));
        let [r, g, b] = hsl_to_rgb(rng.below(360) as f32, 0.45, 0.6);

        let model = glb::encode(&mesh, [r, g, b, 1.0]);
        let board = views_svg([r, g, b]);
        let artefacts = vec![
            write_file(dir, output_dir, "model", "model.glb", "model/gltf-binary", &model)?,
            write_file(dir, output_dir, "views", VIEWS_FILE, "image/svg+xml", board.as_bytes())?,
            keep_cut_out(&data_dir.join(&self.source_picture), dir, output_dir)?,
        ];

        let mut metadata = Map::new();
        metadata.insert("source_model".into(), json!(self.source_model));
        metadata.insert("source_picture".into(), json!(self.source_picture));
        metadata.insert("rasteriser".into(), json!(self.rasteriser));
        metadata.insert("azimuth_degrees".into(), json!(0.0));
        metadata.insert("elevation_degrees".into(), json!(0.0));
        metadata.insert("picture_iou".into(), json!(0.95));
        metadata.insert("reprojection".into(), json!({"accepted": true}));
        metadata.insert("texture_size".into(), json!(TEXTURE_SIZE));
        metadata.insert("face_count".into(), json!(mesh.indices.len() / 3));
        Ok(Output { artefacts, metadata })
    }
}

pub fn stages() -> Vec<Stage> {
    vec![
        Stage {
            name: "preparing",
            label: "Finding where the picture was taken from",
            steps: 0,
            millis: 800,
        },
        Stage { name: "texturing", label: "Projecting the source picture", steps: 0, millis: 1200 },
        Stage { name: "writing", label: "Writing the model", steps: 0, millis: 500 },
    ]
}

pub fn schema() -> Value {
    json!({
        "type": "object",
        "required": ["source_model", "source_picture"],
        "additionalProperties": false,
        "properties": {
            "source_model": {
                "description": "Path of the GLB to project the picture onto, relative to the data directory.",
                "type": "string",
                "minLength": 1
            },
            "source_picture": {
                "description": "Path of the picture the model was made from. An opaque one is cut out first.",
                "type": "string",
                "minLength": 1
            },
            "rasteriser": rasteriser_schema(),
            "simulate_failure": {
                "description": "Mock worker only: make the job fail halfway with this error code.",
                "type": "string",
                "enum": ["out_of_memory", "internal"]
            }
        }
    })
}

#[cfg(test)]
mod tests {
    use glaise_protocol::common::ErrorCode;

    use super::*;
    use crate::files;

    /// A data directory with a model (the vase of `shape.generate`) and a picture.
    fn data_dir() -> tempfile::TempDir {
        let dir = tempfile::tempdir().unwrap();
        let mesh = super::super::shape::vase(3);
        std::fs::write(dir.path().join("model.glb"), glb::encode(&mesh, [0.5, 0.5, 0.5, 1.0]))
            .unwrap();
        std::fs::write(dir.path().join("picture.png"), b"picture").unwrap();
        dir
    }

    fn request(extra: Value) -> Value {
        let mut value = json!({"source_model": "model.glb", "source_picture": "picture.png"});
        value.as_object_mut().unwrap().extend(extra.as_object().unwrap().clone());
        value
    }

    #[test]
    fn the_model_is_written_again_with_the_cut_out_beside_it() {
        let dir = data_dir();
        let output_dir = Path::new("jobs/p");
        std::fs::create_dir_all(dir.path().join(output_dir)).unwrap();
        let params = Params::parse(&request(json!({})), dir.path()).unwrap();
        let written = params.write(dir.path(), &dir.path().join(output_dir), output_dir).unwrap();
        let roles: Vec<_> = written.artefacts.iter().map(|a| a.role.as_str()).collect();
        assert_eq!(roles, ["model", "views", "cut_out"]);
        assert_eq!(written.artefacts[2].path, "jobs/p/cut_out.png");
        assert_eq!(std::fs::read(dir.path().join("jobs/p/cut_out.png")).unwrap(), b"picture");
        let (mesh, _) = rigged::read(&dir.path().join("jobs/p/model.glb")).unwrap();
        let (source, _) = rigged::read(&dir.path().join("model.glb")).unwrap();
        assert_eq!(mesh.indices.len(), source.indices.len()); // the mesh never changes
        assert_eq!(written.metadata["source_model"], "model.glb");
        assert_eq!(written.metadata["rasteriser"], "glaise");
        assert_eq!(written.metadata["reprojection"]["accepted"], true);
    }

    #[test]
    fn the_task_is_advertised_with_its_schema_and_a_model_that_is_code() {
        use crate::profile::{Profile, ProfileKind};
        let profile = Profile::new(ProfileKind::Shape);
        let task = profile.manifest.tasks.iter().find(|t| t.name == TASK).unwrap();
        assert_eq!(task.model.as_deref(), Some(MODEL));
        assert!(task.models.is_empty(), "one model: nothing to choose");
        assert_eq!(task.params_schema["required"], json!(["source_model", "source_picture"]));
        let model = profile.model(Some(MODEL)).unwrap();
        assert_eq!(model.role.as_deref(), Some("projection"));
        assert_eq!(model.download_mb, None);
    }

    #[test]
    fn parse_refuses_a_missing_or_escaping_path_and_unknown_fields() {
        let dir = data_dir();
        for (name, path) in [
            ("source_model", "../model.glb"),
            ("source_picture", "/etc/passwd"),
            ("source_model", "missing.glb"),
            ("source_picture", "missing.png"),
        ] {
            let error = Params::parse(&request(json!({ name: path })), dir.path()).unwrap_err();
            assert!(error.contains(name), "{error}");
        }
        assert!(Params::parse(&json!({"source_model": "model.glb"}), dir.path()).is_err());
        assert!(Params::parse(&request(json!({"seed": 3})), dir.path()).is_err());
        let refused = Params::parse(&request(json!({"rasteriser": "x"})), dir.path());
        assert!(refused.unwrap_err().contains("`rasteriser`"));
    }

    #[test]
    fn nvdiffrast_is_refused_until_it_is_downloaded() {
        let dir = data_dir();
        let asked = request(json!({"rasteriser": "nvdiffrast"}));
        let params = Params::parse(&asked, dir.path()).unwrap();
        let refusal = params.refusal(dir.path()).expect("nvdiffrast is not downloaded");
        assert_eq!(refusal.code, ErrorCode::ModelMissing);
        files::set_complete(dir.path(), crate::tasks::shape::NVDIFFRAST, true).unwrap();
        assert!(params.refusal(dir.path()).is_none());
    }
}
