//! `animation.generate`: gives a rigged model a clip, like the real animation worker.
//!
//! Whatever the prompt says, the bones rock from side to side for two seconds (see
//! [`crate::rigged::sway`]); the seed only shifts the rocking.
//!
//! The model of the real worker forbids commercial use and is only downloaded when the user
//! agrees (ADR 0021). The simulation plays the same scene: until one job came with `download`
//! true, a job without it fails with `model_missing`. What it remembers is an empty file in the
//! data directory, as the real worker's answer is the model's files on disk.

use std::io;
use std::path::{Path, PathBuf};

use glaise_protocol::common::{ErrorCode, ErrorInfo};
use serde::Deserialize;
use serde_json::{Map, Value, json};

use super::rig::{FBX, GLB, write_file};
use super::{Output, SimulatedFailure, Stage, default_seed, safe_relative};
use crate::{fbx, rigged};

pub const TASK: &str = "animation.generate";
pub const MODEL: &str = "unimate";

const MAX_TRIES: u32 = 4;
const MAX_PROMPT_CHARS: usize = 500;
const CLIP_SECONDS: f32 = 2.0;
/// Stands for the files of the model: present once a job was allowed to "download" them.
const DOWNLOADED: &str = "models/simulated/unimate";

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Params {
    /// Path of a rigged GLB artefact, relative to the data directory.
    rig: String,
    /// The movement, in words.
    prompt: String,
    #[serde(default = "one")]
    tries: u32,
    seed: Option<u32>,
    /// Whether the end of the clip must meet its start.
    #[serde(default, rename = "loop")]
    looped: bool,
    /// Whether the model may be downloaded when its files are not on the machine.
    #[serde(default)]
    download: bool,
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
        let length = params.prompt.trim().chars().count();
        if length == 0 || length > MAX_PROMPT_CHARS {
            return Err(format!("`prompt` must have from 1 to {MAX_PROMPT_CHARS} characters"));
        }
        let rig = safe_relative(&params.rig).map_err(|e| format!("`rig`: {e}"))?;
        if !data_dir.join(rig).is_file() {
            return Err(format!("`rig`: no file `{}` in the data directory", params.rig));
        }
        Ok(params)
    }

    /// The reason not to start at all: the model is not there and may not be downloaded.
    pub fn refusal(&self, data_dir: &Path) -> Option<ErrorInfo> {
        let missing = !self.download && !downloaded(data_dir).is_file();
        missing.then(|| {
            ErrorInfo::new(
                ErrorCode::ModelMissing,
                "The files of UniMate (simulated) are not on this machine. \
                 Start the task again with `download` set to true to fetch them.",
            )
        })
    }

    pub fn stages(&self) -> Vec<Stage> {
        vec![
            Stage {
                name: "animating",
                label: "Drawing the movement",
                steps: self.tries,
                millis: 3000 * u64::from(self.tries),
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
        if self.download {
            let marker = downloaded(data_dir);
            if let Some(folder) = marker.parent() {
                std::fs::create_dir_all(folder)?;
            }
            std::fs::write(marker, b"")?;
        }
        let (mesh, colour) = rigged::read(&data_dir.join(&self.rig))?;
        let rig = rigged::rig_for(&mesh);
        let seed = self.seed.unwrap_or_else(|| default_seed(&self.prompt));
        let clip = rigged::sway(&rig, CLIP_SECONDS, u64::from(seed));
        let glb = rigged::encode(&mesh, colour, &rig, Some(&clip));
        let fbx = fbx::encode(&mesh);
        let artefacts = vec![
            write_file(dir, output_dir, "animation", "animation.glb", GLB, &glb)?,
            write_file(dir, output_dir, "fbx", "animation.fbx", FBX, fbx.as_bytes())?,
        ];

        let mut metadata = Map::new();
        metadata.insert("duration_s".into(), json!(CLIP_SECONDS));
        metadata.insert("bone_count".into(), json!(rig.bones.len()));
        metadata.insert("tries".into(), json!(self.tries));
        metadata.insert("seed".into(), json!(seed));
        metadata.insert("loop".into(), json!(self.looped));
        metadata.insert("source_rig".into(), json!(self.rig));
        Ok(Output { artefacts, metadata })
    }
}

fn downloaded(data_dir: &Path) -> PathBuf {
    data_dir.join(DOWNLOADED)
}

pub fn schema() -> Value {
    json!({
        "type": "object",
        "required": ["rig", "prompt"],
        "additionalProperties": false,
        "properties": {
            "rig": {
                "description": "Path of a rigged GLB artefact, relative to the data directory.",
                "type": "string"
            },
            "prompt": {
                "description": "The movement, in words: one sentence, or several to chain.",
                "type": "string",
                "minLength": 1,
                "maxLength": MAX_PROMPT_CHARS
            },
            "tries": {
                "description": "How many clips are drawn; the one with the fewest measured defects is kept.",
                "type": "integer",
                "minimum": 1,
                "maximum": MAX_TRIES,
                "default": 1
            },
            "seed": { "type": "integer", "minimum": 0, "maximum": u32::MAX },
            "loop": {
                "description": "Make the end of the clip meet its start.",
                "type": "boolean",
                "default": false
            },
            "download": {
                "description": "Allow the model to be downloaded when its files are not on this machine. Its licence forbids commercial use.",
                "type": "boolean",
                "default": false
            },
            "simulate_failure": {
                "description": "Mock worker only: make the job fail halfway with this error code.",
                "type": "string",
                "enum": ["out_of_memory", "internal"]
            }
        }
    })
}
