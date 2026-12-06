//! `rig.generate`: gives a 3D model a skeleton and skin weights, like the real rig worker.
//!
//! The model is read back, a chain of bones is laid along its height and each vertex follows the
//! bones nearest to it (see [`crate::rigged`]). Nothing looks at what the model shows: a vase
//! gets a spine. The FBX file holds the mesh alone, without the skeleton.

use std::io;
use std::path::Path;

use glaise_protocol::common::Artefact;
use serde::Deserialize;
use serde_json::{Map, Value, json};

use super::{Output, SimulatedFailure, Stage, artefact_path, default_seed, safe_relative};
use crate::{fbx, rigged};

pub const TASK: &str = "rig.generate";
pub const MODEL: &str = "skintokens";

/// The real worker draws a rig several times and keeps the best: here the number is only kept.
const MAX_TRIES: u32 = 3;

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Params {
    /// Path of a GLB model artefact, relative to the data directory.
    #[serde(alias = "model")]
    source_model: String,
    #[serde(default = "one")]
    tries: u32,
    seed: Option<u32>,
    pub simulate_failure: Option<SimulatedFailure>,
}

fn one() -> u32 {
    1
}

impl Params {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        if !(1..=MAX_TRIES).contains(&params.tries) {
            return Err(format!("`tries` must be from 1 to {MAX_TRIES}, got {}", params.tries));
        }
        let model =
            safe_relative(&params.source_model).map_err(|e| format!("`source_model`: {e}"))?;
        if !data_dir.join(model).is_file() {
            return Err(format!(
                "`source_model`: no file `{}` in the data directory",
                params.source_model
            ));
        }
        Ok(params)
    }

    pub fn stages(&self) -> Vec<Stage> {
        vec![
            Stage {
                name: "rigging",
                label: "Finding the skeleton and the skin weights",
                steps: self.tries,
                millis: 2500 * u64::from(self.tries),
            },
            Stage {
                name: "writing",
                label: "Writing the GLB and FBX files",
                steps: 0,
                millis: 600,
            },
        ]
    }

    pub fn write(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let (mesh, colour) = rigged::read(&data_dir.join(&self.source_model))?;
        let rig = rigged::rig_for(&mesh);
        let glb = rigged::encode(&mesh, colour, &rig, None);
        let artefacts = vec![
            write_file(dir, output_dir, "rig", "rig.glb", GLB, &glb)?,
            write_file(dir, output_dir, "fbx", "rig.fbx", FBX, fbx::encode(&mesh).as_bytes())?,
        ];

        let mut metadata = Map::new();
        metadata.insert("bone_count".into(), json!(rig.bones.len()));
        metadata.insert("tries".into(), json!(self.tries));
        metadata.insert(
            "seed".into(),
            json!(self.seed.unwrap_or_else(|| default_seed(&self.source_model))),
        );
        metadata.insert("source_model".into(), json!(self.source_model));
        Ok(Output { artefacts, metadata })
    }
}

pub const GLB: &str = "model/gltf-binary";
/// FBX has no registered media type: a browser is told it is a file to save.
pub const FBX: &str = "application/octet-stream";

/// Write one file of a result and describe it as an artefact.
pub fn write_file(
    dir: &Path,
    output_dir: &Path,
    role: &str,
    name: &str,
    media_type: &str,
    bytes: &[u8],
) -> io::Result<Artefact> {
    std::fs::write(dir.join(name), bytes)?;
    Ok(Artefact {
        role: role.into(),
        path: artefact_path(output_dir, name),
        media_type: media_type.into(),
        bytes: bytes.len() as u64,
    })
}

pub fn schema() -> Value {
    json!({
        "type": "object",
        "required": ["source_model"],
        "additionalProperties": false,
        "properties": {
            "source_model": {
                "description": "Path of a GLB model artefact, relative to the data directory.",
                "type": "string"
            },
            "tries": {
                "description": "How many rigs are drawn; the one with the fewest measured defects is kept.",
                "type": "integer",
                "minimum": 1,
                "maximum": MAX_TRIES,
                "default": 1
            },
            "seed": { "type": "integer", "minimum": 0, "maximum": u32::MAX },
            "simulate_failure": {
                "description": "Mock worker only: make the job fail halfway with this error code.",
                "type": "string",
                "enum": ["out_of_memory", "internal"]
            }
        }
    })
}
