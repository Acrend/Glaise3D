//! `assembly.place` and `assembly.merge`: putting the pieces of a character back together.
//!
//! The real worker measures the pieces and the picture of the whole character. This one
//! stacks the pieces where a body, a head or an arm usually is, and answers a merge with one
//! simulated model. The parameters and the files are the real ones.

use std::io;
use std::path::Path;

use glaise_protocol::common::Artefact;
use serde::Deserialize;
use serde_json::{Map, Value, json};

use super::{Output, SimulatedFailure, Stage, artefact_path, default_seed, safe_relative, shape};

pub const PLACE_TASK: &str = "assembly.place";
pub const MERGE_TASK: &str = "assembly.merge";

const ROLES: [&str; 11] = [
    "body",
    "head_hair",
    "head",
    "hair",
    "torso",
    "legs",
    "arm",
    "hand",
    "foot",
    "garment",
    "object",
];
const MAX_PIECES: usize = 12;

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct PlacedPiece {
    id: String,
    model: String,
    role: String,
    cutout: Option<String>,
    #[allow(dead_code)] // Only the real worker removes the mannequin of a hair piece.
    key: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PlaceParams {
    master: String,
    master_cutout: Option<String>,
    block: Option<String>,
    pieces: Vec<PlacedPiece>,
    pub simulate_failure: Option<SimulatedFailure>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct MergedPiece {
    model: String,
    matrix: Option<Vec<f64>>,
    role: Option<String>,
    #[allow(dead_code)] // Only the real worker cleans the key colour of a hair piece.
    key: Option<String>,
    cutout: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MergeParams {
    master: String,
    pieces: Vec<MergedPiece>,
    #[serde(default = "default_atlas")]
    atlas: u32,
    pub simulate_failure: Option<SimulatedFailure>,
}

fn default_atlas() -> u32 {
    4096
}

fn existing(name: &str, path: &str, data_dir: &Path) -> Result<(), String> {
    let relative = safe_relative(path).map_err(|e| format!("`{name}`: {e}"))?;
    if data_dir.join(relative).is_file() {
        Ok(())
    } else {
        Err(format!("`{name}`: no file `{path}` in the data directory"))
    }
}

fn known_role(role: &str) -> Result<(), String> {
    if ROLES.contains(&role) { Ok(()) } else { Err(format!("unknown role `{role}`")) }
}

impl PlaceParams {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        if params.pieces.is_empty() || params.pieces.len() > MAX_PIECES {
            return Err(format!("`pieces` must hold 1 to {MAX_PIECES} pieces"));
        }
        existing("master", &params.master, data_dir)?;
        for (name, path) in [("master_cutout", &params.master_cutout), ("block", &params.block)] {
            if let Some(path) = path {
                existing(name, path, data_dir)?;
            }
        }
        for piece in &params.pieces {
            known_role(&piece.role)?;
            existing("pieces.model", &piece.model, data_dir)?;
            if let Some(cutout) = &piece.cutout {
                existing("pieces.cutout", cutout, data_dir)?;
            }
        }
        Ok(params)
    }

    pub fn write(&self, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let mut placed = Vec::new();
        let mut aside = 0.0;
        for piece in &self.pieces {
            let (position, scale, mirrored) = usual_place(&piece.role, &mut aside);
            placed.push(entry(piece, position, scale, false));
            if mirrored {
                placed.push(entry(piece, position, scale, true));
            }
        }
        let placement = json!({ "pieces": placed, "fit": { "method": "proportions" } });
        let text = serde_json::to_string_pretty(&placement).map_err(io::Error::other)?;
        std::fs::write(dir.join("placement.json"), &text)?;
        let artefact = Artefact {
            role: "placement".into(),
            path: artefact_path(output_dir, "placement.json"),
            media_type: "application/json".into(),
            bytes: text.len() as u64,
        };
        let mut metadata = Map::new();
        metadata.insert("pieces".into(), json!(self.pieces.len()));
        metadata.insert("method".into(), json!("proportions"));
        Ok(Output { artefacts: vec![artefact], metadata })
    }
}

/// Where a piece of this role usually is on a body one unit tall that stands on the floor,
/// its size, and whether its mirror image exists too. A garment or an object is put aside.
fn usual_place(role: &str, aside: &mut f64) -> ([f64; 3], f64, bool) {
    match role {
        "body" => ([0.0, 0.0, 0.0], 1.0, false),
        "legs" => ([0.0, 0.0, 0.0], 0.62, false),
        "torso" => ([0.0, 0.5, 0.0], 0.4, false),
        "head" | "head_hair" => ([0.0, 0.82, 0.0], 0.23, false),
        "hair" => ([0.0, 0.9, 0.0], 0.22, false),
        "arm" => ([0.22, 0.45, 0.0], 0.42, true),
        "hand" => ([0.26, 0.4, 0.0], 0.13, true),
        "foot" => ([0.08, 0.0, 0.0], 0.1, true),
        _ => {
            *aside += 0.6;
            ([*aside, 0.0, 0.0], 1.0, false)
        }
    }
}

fn entry(piece: &PlacedPiece, position: [f64; 3], scale: f64, mirror: bool) -> Value {
    let side = if mirror { -1.0 } else { 1.0 };
    let [x, y, z] = [position[0] * side, position[1], position[2]];
    // Row-major, as the merge reads it: a mirrored piece has a negative scale in X.
    let matrix =
        [scale * side, 0.0, 0.0, x, 0.0, scale, 0.0, y, 0.0, 0.0, scale, z, 0.0, 0.0, 0.0, 1.0];
    json!({
        "id": piece.id,
        "role": piece.role,
        "position": [x, y, z],
        "rotation": [0.0, 0.0, 0.0],
        "scale": scale,
        "mirror": mirror,
        "matrix": matrix,
        "note": "placed by the usual proportions"
    })
}

impl MergeParams {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        if params.pieces.len() < 2 || params.pieces.len() > MAX_PIECES {
            return Err(format!("`pieces` must hold 2 to {MAX_PIECES} pieces"));
        }
        if ![1024, 2048, 4096].contains(&params.atlas) {
            return Err("`atlas` must be 1024, 2048 or 4096".into());
        }
        existing("master", &params.master, data_dir)?;
        for piece in &params.pieces {
            existing("pieces.model", &piece.model, data_dir)?;
            if let Some(cutout) = &piece.cutout {
                existing("pieces.cutout", cutout, data_dir)?;
            }
            if let Some(role) = &piece.role {
                known_role(role)?;
            }
            if piece.matrix.as_ref().is_some_and(|matrix| matrix.len() != 16) {
                return Err("`pieces.matrix` must hold 16 numbers".into());
            }
        }
        Ok(params)
    }

    pub fn write(&self, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        // One simulated model stands for the merged character; it depends on what was merged.
        let models: String = self.pieces.iter().map(|piece| piece.model.as_str()).collect();
        let (model, views, mut metadata) =
            shape::write_vase(default_seed(&models), dir, output_dir)?;
        metadata.insert("pieces".into(), json!(self.pieces.len()));
        metadata.insert("atlas".into(), json!(self.atlas));
        metadata.insert("source_image".into(), json!(self.master));
        Ok(Output { artefacts: vec![model, views], metadata })
    }
}

pub fn place_stages() -> Vec<Stage> {
    vec![Stage { name: "placing", label: "Placing the pieces", steps: 4, millis: 1200 }]
}

pub fn merge_stages() -> Vec<Stage> {
    vec![
        Stage { name: "merging", label: "Merging the pieces", steps: 4, millis: 1500 },
        Stage { name: "atlas", label: "Building the atlas", steps: 0, millis: 900 },
    ]
}

fn path(description: &str) -> Value {
    json!({ "description": description, "type": "string", "minLength": 1 })
}

fn failure() -> Value {
    json!({
        "description": "Mock worker only: make the job fail halfway with this error code.",
        "type": "string",
        "enum": ["out_of_memory", "internal"]
    })
}

pub fn place_schema() -> Value {
    json!({
        "type": "object",
        "required": ["master", "pieces"],
        "additionalProperties": false,
        "properties": {
            "master": path("Path of the picture of the whole character."),
            "master_cutout": path("Path of that picture with its background removed."),
            "block": path("Path of a GLB of the whole character in one block."),
            "pieces": {
                "type": "array",
                "minItems": 1,
                "maxItems": MAX_PIECES,
                "items": {
                    "type": "object",
                    "required": ["id", "model", "role"],
                    "additionalProperties": false,
                    "properties": {
                        "id": { "type": "string" },
                        "model": path("Path of the GLB of the piece."),
                        "role": { "type": "string", "enum": ROLES },
                        "cutout": path("Path of the picture of the piece without its background."),
                        "key": { "type": "string" }
                    }
                }
            },
            "simulate_failure": failure()
        }
    })
}

pub fn merge_schema() -> Value {
    json!({
        "type": "object",
        "required": ["master", "pieces"],
        "additionalProperties": false,
        "properties": {
            "master": path("Path of the picture of the whole character."),
            "pieces": {
                "type": "array",
                "minItems": 2,
                "maxItems": MAX_PIECES,
                "items": {
                    "type": "object",
                    "required": ["model"],
                    "additionalProperties": false,
                    "properties": {
                        "model": path("Path of the GLB of the piece."),
                        "matrix": {
                            "description": "Where the piece goes: 16 numbers, row by row.",
                            "type": "array",
                            "items": { "type": "number" },
                            "minItems": 16,
                            "maxItems": 16
                        },
                        "role": { "type": "string", "enum": ROLES },
                        "key": { "type": "string" },
                        "cutout": path("Path of the picture of the piece without its background.")
                    }
                }
            },
            "atlas": { "type": "integer", "enum": [1024, 2048, 4096], "default": 4096 },
            "simulate_failure": failure()
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn with_files() -> tempfile::TempDir {
        let dir = tempfile::tempdir().unwrap();
        std::fs::create_dir_all(dir.path().join("jobs/a")).unwrap();
        for name in ["image.png", "body.glb", "arm.glb"] {
            std::fs::write(dir.path().join("jobs/a").join(name), "x").unwrap();
        }
        dir
    }

    fn pieces() -> Value {
        json!([
            { "id": "b", "model": "jobs/a/body.glb", "role": "body" },
            { "id": "a", "model": "jobs/a/arm.glb", "role": "arm" }
        ])
    }

    #[test]
    fn an_arm_is_placed_twice_the_second_mirrored() {
        let dir = with_files();
        let params = json!({ "master": "jobs/a/image.png", "pieces": pieces() });
        let params = PlaceParams::parse(&params, dir.path()).unwrap();
        let out = dir.path().join("jobs/b");
        std::fs::create_dir_all(&out).unwrap();
        let written = params.write(&out, Path::new("jobs/b")).unwrap();
        assert_eq!(written.artefacts[0].role, "placement");
        let text = std::fs::read_to_string(out.join("placement.json")).unwrap();
        let placement: Value = serde_json::from_str(&text).unwrap();
        let placed = placement["pieces"].as_array().unwrap();
        let summary: Vec<(&str, bool, f64)> = placed
            .iter()
            .map(|piece| {
                let x = piece["matrix"][0].as_f64().unwrap();
                (piece["id"].as_str().unwrap(), piece["mirror"].as_bool().unwrap(), x)
            })
            .collect();
        assert_eq!(summary, [("b", false, 1.0), ("a", false, 0.42), ("a", true, -0.42)]);
        assert_eq!(placed[2]["position"][0], -0.22);
    }

    #[test]
    fn a_merge_gives_one_model() {
        let dir = with_files();
        let merged = json!([
            { "model": "jobs/a/body.glb", "role": "body" },
            { "model": "jobs/a/arm.glb", "role": "arm" }
        ]);
        let params = json!({ "master": "jobs/a/image.png", "pieces": merged, "atlas": 2048 });
        let params = MergeParams::parse(&params, dir.path()).unwrap();
        let out = dir.path().join("jobs/c");
        std::fs::create_dir_all(&out).unwrap();
        let written = params.write(&out, Path::new("jobs/c")).unwrap();
        let roles: Vec<&str> = written.artefacts.iter().map(|a| a.role.as_str()).collect();
        assert_eq!(roles, ["model", "views"]);
        assert_eq!(written.metadata["pieces"], 2);
        assert!(out.join("model.glb").is_file());
        assert!(out.join("views.svg").is_file());
    }

    #[test]
    fn wrong_requests_are_refused() {
        let dir = with_files();
        let master = "jobs/a/image.png";
        let one = json!([{ "id": "b", "model": "jobs/a/body.glb", "role": "body" }]);
        let tail = json!([{ "id": "t", "model": "jobs/a/body.glb", "role": "tail" }]);
        let lost = json!([{ "id": "b", "model": "jobs/a/none.glb", "role": "body" }]);
        let short = json!([
            { "model": "jobs/a/body.glb", "matrix": [1, 0, 0] },
            { "model": "jobs/a/arm.glb" }
        ]);
        assert!(
            PlaceParams::parse(&json!({ "master": master, "pieces": [] }), dir.path()).is_err()
        );
        assert!(
            PlaceParams::parse(&json!({ "master": master, "pieces": tail }), dir.path()).is_err()
        );
        assert!(
            PlaceParams::parse(&json!({ "master": master, "pieces": lost }), dir.path()).is_err()
        );
        assert!(
            MergeParams::parse(&json!({ "master": master, "pieces": one }), dir.path()).is_err()
        );
        assert!(
            MergeParams::parse(&json!({ "master": master, "pieces": short }), dir.path()).is_err()
        );
        let two = json!([{ "model": "jobs/a/body.glb" }, { "model": "jobs/a/arm.glb" }]);
        let atlas = json!({ "master": master, "pieces": two, "atlas": 512 });
        assert!(MergeParams::parse(&atlas, dir.path()).is_err());
    }
}
