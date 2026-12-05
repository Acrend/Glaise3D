//! The pictures made from a picture: an edit by an instruction, the front and the other views
//! of a character taken from a photograph, a piece of a character.
//!
//! The real worker gives the source picture to its model with a sentence; this one only draws
//! another abstract picture with a caption that says what was asked. The parameters are the
//! real ones, so that the interface is exercised as it will be used.

use std::io;
use std::path::Path;

use glaise_protocol::common::Artefact;
use serde::Deserialize;
use serde_json::{Map, Value, json};

use super::{Output, SimulatedFailure, artefact_path, default_seed, image, safe_relative};

pub const EDIT_TASK: &str = "image.edit";
pub const CHARACTER_TASK: &str = "image.character";
pub const VIEW_TASK: &str = "image.view";
pub const PIECE_TASK: &str = "image.piece";

/// A character sheet is taller than wide; an edit and a piece are square here (the real edit
/// keeps the proportions of its source).
const SHEET: (u32, u32) = (832, 1248);
const SQUARE: (u32, u32) = (1024, 1024);

/// How the character stands on its sheet.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "snake_case")]
enum Pose {
    #[default]
    A,
    T,
    Original,
}

impl Pose {
    fn name(self) -> &'static str {
        match self {
            Self::A => "a",
            Self::T => "t",
            Self::Original => "original",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "snake_case")]
enum View {
    Back,
    Left,
    Right,
}

/// The pieces a character can be split into.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "snake_case")]
enum Role {
    Body,
    HeadHair,
    Head,
    Hair,
    Torso,
    Legs,
    Arm,
    Hand,
    Foot,
    Garment,
    Object,
}

impl Role {
    fn label(self) -> &'static str {
        match self {
            Self::Body => "Body",
            Self::HeadHair => "Head and hair",
            Self::Head => "Head",
            Self::Hair => "Hair",
            Self::Torso => "Torso",
            Self::Legs => "Legs",
            Self::Arm => "Arm",
            Self::Hand => "Hand",
            Self::Foot => "Foot",
            Self::Garment => "Garment",
            Self::Object => "Object",
        }
    }

    /// One arm, hand or foot is drawn; the other side is its mirror image.
    fn mirror(self) -> bool {
        matches!(self, Self::Arm | Self::Hand | Self::Foot)
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Edit {
    image: String,
    instruction: String,
    seed: Option<u32>,
    simulate_failure: Option<SimulatedFailure>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Character {
    image: String,
    subject: Option<String>,
    precision: Option<String>,
    #[serde(default)]
    pose: Pose,
    #[serde(default)]
    keep_held: bool,
    seed: Option<u32>,
    simulate_failure: Option<SimulatedFailure>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct OtherView {
    image: String,
    view: View,
    #[serde(default)]
    pose: Pose,
    seed: Option<u32>,
    simulate_failure: Option<SimulatedFailure>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Piece {
    image: String,
    role: Role,
    what: Option<String>,
    prompt: Option<String>,
    seed: Option<u32>,
    simulate_failure: Option<SimulatedFailure>,
}

/// Validated parameters of any of the four tasks, reduced to what the drawing needs.
#[derive(Debug, Clone)]
pub struct Params {
    image: String,
    caption: String,
    size: (u32, u32),
    seed: Option<u32>,
    /// What the task adds to the metadata of its result.
    facts: Map<String, Value>,
    pub simulate_failure: Option<SimulatedFailure>,
}

impl Params {
    pub fn parse(task: &str, value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params = match task {
            EDIT_TASK => {
                let edit: Edit = read(value)?;
                let instruction = edit.instruction.trim();
                if instruction.is_empty() {
                    return Err("`instruction` must not be empty".into());
                }
                Self {
                    caption: instruction.to_string(),
                    image: edit.image,
                    size: SQUARE,
                    seed: edit.seed,
                    facts: Map::new(),
                    simulate_failure: edit.simulate_failure,
                }
            }
            CHARACTER_TASK => {
                let sheet: Character = read(value)?;
                let who = sheet.subject.as_deref().map(str::trim).filter(|who| !who.is_empty());
                let mut facts = Map::new();
                facts.insert("view".into(), json!("front"));
                facts.insert("pose".into(), json!(sheet.pose.name()));
                facts.insert("keep_held".into(), json!(sheet.keep_held));
                if let Some(precision) = &sheet.precision {
                    facts.insert("precision".into(), json!(precision));
                }
                Self {
                    caption: who.map_or("Character, front".into(), |who| format!("{who}, front")),
                    image: sheet.image,
                    size: SHEET,
                    seed: sheet.seed,
                    facts,
                    simulate_failure: sheet.simulate_failure,
                }
            }
            VIEW_TASK => {
                let other: OtherView = read(value)?;
                let (name, caption) = match other.view {
                    View::Back => ("back", "Character, back"),
                    View::Left => ("left", "Character, left side"),
                    View::Right => ("right", "Character, right side"),
                };
                let mut facts = Map::new();
                facts.insert("view".into(), json!(name));
                facts.insert("pose".into(), json!(other.pose.name()));
                Self {
                    caption: caption.into(),
                    image: other.image,
                    size: SHEET,
                    seed: other.seed,
                    facts,
                    simulate_failure: other.simulate_failure,
                }
            }
            PIECE_TASK => {
                let piece: Piece = read(value)?;
                let what = piece.what.as_deref().map(str::trim).filter(|what| !what.is_empty());
                let mut facts = Map::new();
                facts.insert("role".into(), value["role"].clone());
                facts.insert("mirror".into(), json!(piece.role.mirror()));
                if piece.role == Role::Hair && piece.prompt.is_none() {
                    // The colour of the mannequin that carries the hair, removed afterwards.
                    facts.insert("key".into(), json!("bright green"));
                }
                Self {
                    caption: what.map_or(piece.role.label().into(), |what| {
                        format!("{}: {what}", piece.role.label())
                    }),
                    image: piece.image,
                    size: SQUARE,
                    seed: piece.seed,
                    facts,
                    simulate_failure: piece.simulate_failure,
                }
            }
            other => return Err(format!("unknown task `{other}`")),
        };
        let source = safe_relative(&params.image).map_err(|e| format!("`image`: {e}"))?;
        if !data_dir.join(source).is_file() {
            return Err(format!("`image`: no file `{}` in the data directory", params.image));
        }
        Ok(params)
    }

    pub fn write(&self, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        // The source is part of the seed: the same request on another picture differs.
        let seed =
            self.seed.unwrap_or_else(|| default_seed(&format!("{}{}", self.image, self.caption)));
        let (width, height) = self.size;
        let svg = image::render(&self.caption, width, height, u64::from(seed));
        std::fs::write(dir.join("image.svg"), &svg)?;

        let artefact = Artefact {
            role: "image".into(),
            path: artefact_path(output_dir, "image.svg"),
            media_type: "image/svg+xml".into(),
            bytes: svg.len() as u64,
        };
        let mut metadata = self.facts.clone();
        metadata.insert("seed".into(), json!(seed));
        metadata.insert("width".into(), json!(width));
        metadata.insert("height".into(), json!(height));
        metadata.insert("source_image".into(), json!(self.image));
        metadata.insert("prompt_sent".into(), json!(self.caption));
        Ok(Output { artefacts: vec![artefact], metadata })
    }
}

fn read<T: serde::de::DeserializeOwned>(value: &Value) -> Result<T, String> {
    serde_json::from_value(value.clone()).map_err(|e| e.to_string())
}

/// The JSON Schema of one of the four tasks.
pub fn schema(task: &str) -> Value {
    let pose = json!({ "type": "string", "enum": ["a", "t", "original"], "default": "a" });
    let (required, own) = match task {
        EDIT_TASK => (
            json!(["image", "instruction"]),
            json!({ "instruction": { "type": "string", "minLength": 1 } }),
        ),
        CHARACTER_TASK => (
            json!(["image"]),
            json!({
                "subject": {
                    "description": "Which person of the picture, in words, when there are several.",
                    "type": "string"
                },
                "precision": { "type": "string" },
                "pose": pose,
                "keep_held": { "type": "boolean", "default": false }
            }),
        ),
        VIEW_TASK => (
            json!(["image", "view"]),
            json!({
                "view": { "type": "string", "enum": ["back", "left", "right"] },
                "pose": pose
            }),
        ),
        _ => (
            json!(["image", "role"]),
            json!({
                "role": {
                    "type": "string",
                    "enum": [
                        "body", "head_hair", "head", "hair", "torso", "legs", "arm", "hand",
                        "foot", "garment", "object"
                    ]
                },
                "what": {
                    "description": "Which garment or object, in words.",
                    "type": "string"
                },
                "prompt": {
                    "description": "A sentence of your own in place of the one of the role.",
                    "type": "string"
                }
            }),
        ),
    };
    let mut properties = json!({
        "image": {
            "description": "Path of an image artefact, relative to the data directory.",
            "type": "string",
            "minLength": 1
        },
        "seed": { "type": "integer", "minimum": 0, "maximum": u32::MAX },
        "simulate_failure": {
            "description": "Mock worker only: make the job fail halfway with this error code.",
            "type": "string",
            "enum": ["out_of_memory", "internal"]
        }
    });
    if let (Some(all), Value::Object(own)) = (properties.as_object_mut(), own) {
        all.extend(own);
    }
    json!({
        "type": "object",
        "required": required,
        "additionalProperties": false,
        "properties": properties
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A data directory holding one source picture, removed when the guard is dropped.
    fn with_source() -> tempfile::TempDir {
        let dir = tempfile::tempdir().unwrap();
        std::fs::create_dir_all(dir.path().join("jobs/a")).unwrap();
        std::fs::write(dir.path().join("jobs/a/image.svg"), "<svg/>").unwrap();
        dir
    }

    const SOURCE: &str = "jobs/a/image.svg";

    #[test]
    fn each_task_says_what_it_was_asked() {
        let dir = with_source();
        let cases = [
            (
                EDIT_TASK,
                json!({ "image": SOURCE, "instruction": " remove the hat " }),
                "remove the hat",
            ),
            (
                CHARACTER_TASK,
                json!({ "image": SOURCE, "subject": "the woman on the left" }),
                "the woman on the left, front",
            ),
            (
                CHARACTER_TASK,
                json!({ "image": SOURCE, "pose": "t", "keep_held": true }),
                "Character, front",
            ),
            (VIEW_TASK, json!({ "image": SOURCE, "view": "back" }), "Character, back"),
            (PIECE_TASK, json!({ "image": SOURCE, "role": "head_hair" }), "Head and hair"),
            (
                PIECE_TASK,
                json!({ "image": SOURCE, "role": "garment", "what": "the red cape" }),
                "Garment: the red cape",
            ),
        ];
        for (task, params, caption) in cases {
            let parsed = Params::parse(task, &params, dir.path()).unwrap();
            assert_eq!(parsed.caption, caption, "{task}");
        }
    }

    #[test]
    fn a_piece_reports_its_role_and_whether_it_is_mirrored() {
        let dir = with_source();
        let out = dir.path().join("jobs/b");
        std::fs::create_dir_all(&out).unwrap();
        let arm = Params::parse(PIECE_TASK, &json!({ "image": SOURCE, "role": "arm" }), dir.path());
        let written = arm.unwrap().write(&out, Path::new("jobs/b")).unwrap();
        assert_eq!(written.metadata["role"], "arm");
        assert_eq!(written.metadata["mirror"], true);
        assert_eq!(written.metadata["width"], 1024);
        assert_eq!(written.artefacts[0].path, "jobs/b/image.svg");

        let hair =
            Params::parse(PIECE_TASK, &json!({ "image": SOURCE, "role": "hair" }), dir.path());
        assert_eq!(hair.unwrap().facts["key"], "bright green");
    }

    #[test]
    fn wrong_requests_are_refused() {
        let dir = with_source();
        let refused = [
            (EDIT_TASK, json!({ "image": SOURCE, "instruction": "  " })),
            (EDIT_TASK, json!({ "image": "jobs/missing/image.svg", "instruction": "x" })),
            (EDIT_TASK, json!({ "image": "../x.svg", "instruction": "x" })),
            (CHARACTER_TASK, json!({ "image": SOURCE, "pose": "sitting" })),
            (VIEW_TASK, json!({ "image": SOURCE, "view": "front" })),
            (PIECE_TASK, json!({ "image": SOURCE, "role": "tail" })),
            (PIECE_TASK, json!({ "image": SOURCE, "role": "arm", "colour": "red" })),
        ];
        for (task, params) in refused {
            assert!(Params::parse(task, &params, dir.path()).is_err(), "{task} {params}");
        }
    }

    #[test]
    fn every_schema_requires_the_source_picture() {
        for task in [EDIT_TASK, CHARACTER_TASK, VIEW_TASK, PIECE_TASK] {
            let schema = schema(task);
            assert_eq!(schema["required"][0], "image", "{task}");
            assert!(schema["properties"]["seed"].is_object(), "{task}");
        }
    }
}
