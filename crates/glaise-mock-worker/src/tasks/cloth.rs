//! `cloth.garment` and `cloth.simulate`: clothes for a rigged model, like the real animation
//! worker, on the CPU lane and without a model.
//!
//! The dressed preview renders a simple garment around the body. The garment file is a few
//! bytes, and the dressed clip rocks like any simulated clip.

use std::io;
use std::path::Path;

use serde::Deserialize;
use serde_json::{Map, Value, json};

use super::rig::{GLB, write_file};
use super::{Output, SimulatedFailure, Stage, default_seed, safe_relative};
use crate::{glb, rigged};

pub const GARMENT_TASK: &str = "cloth.garment";
pub const SIMULATE_TASK: &str = "cloth.simulate";

const SLOTS: [&str; 4] = ["upper", "lower", "back", "head"];
const MAX_GARMENTS: usize = 12;
const CLIP_SECONDS: f32 = 2.0;

fn existing(name: &str, path: &str, data_dir: &Path) -> Result<(), String> {
    let relative = safe_relative(path).map_err(|e| format!("`{name}`: {e}"))?;
    if data_dir.join(relative).is_file() {
        Ok(())
    } else {
        Err(format!("`{name}`: no file `{path}` in the data directory"))
    }
}

fn unit(name: &str, value: f64) -> Result<(), String> {
    if (0.0..=1.0).contains(&value) {
        Ok(())
    } else {
        Err(format!("`{name}` must be from 0 to 1, got {value}"))
    }
}

fn half() -> f64 {
    0.5
}

fn yes() -> bool {
    true
}

fn twelve() -> u32 {
    12
}

fn five() -> f64 {
    5.0
}

fn matte() -> f64 {
    0.75
}

fn sheen() -> f64 {
    0.4
}

fn sixteen() -> u32 {
    16
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct GarmentParams {
    look: String,
    rig: String,
    slot: String,
    #[serde(default)]
    pattern: String,
    #[serde(default = "half")]
    length: f64,
    #[serde(default = "half")]
    fullness: f64,
    #[serde(default = "twelve")]
    pleats: u32,
    #[serde(default = "yes")]
    straps: bool,
    #[serde(default = "five")]
    ease_mm: f64,
    #[serde(default)]
    layer: u32,
    #[serde(default = "matte")]
    roughness: f64,
    #[serde(default = "sheen")]
    sheen: f64,
    #[serde(default = "half")]
    stiffness: f64,
    #[serde(default = "half")]
    weight: f64,
    pub simulate_failure: Option<SimulatedFailure>,
}

impl GarmentParams {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        if !params.look.is_empty() {
            existing("look", &params.look, data_dir)?;
        }
        existing("rig", &params.rig, data_dir)?;
        if !SLOTS.contains(&params.slot.as_str()) {
            return Err(format!("`slot` must be one of {SLOTS:?}, got {:?}", params.slot));
        }
        if !params.pattern.is_empty() {
            let pattern: Value =
                serde_json::from_str(&params.pattern).map_err(|e| e.to_string())?;
            let bases = [
                "upper", "lower", "head", "back", "shirt", "pants", "coat", "dress", "suit",
                "custom",
            ];
            if params.pattern.len() > 32768
                || pattern["version"] != 1
                || !pattern["base"].as_str().is_some_and(|base| bases.contains(&base))
            {
                return Err("Invalid garment pattern".into());
            }
        }
        for (name, value) in [
            ("length", params.length),
            ("fullness", params.fullness),
            ("roughness", params.roughness),
            ("sheen", params.sheen),
            ("stiffness", params.stiffness),
            ("weight", params.weight),
        ] {
            unit(name, value)?;
        }
        if params.pleats > 24 {
            return Err(format!("`pleats` must be at most 24, got {}", params.pleats));
        }
        if !(0.0..=30.0).contains(&params.ease_mm) {
            return Err(format!("`ease_mm` must be from 0 to 30, got {}", params.ease_mm));
        }
        if params.layer > 3 {
            return Err(format!("`layer` must be at most 3, got {}", params.layer));
        }
        Ok(params)
    }

    pub fn stages(&self) -> Vec<Stage> {
        vec![
            Stage {
                name: "cloth",
                label: "Cutting the garment to the body",
                steps: 0,
                millis: 1500,
            },
            Stage {
                name: "cloth",
                label: "Painting the garment from its model",
                steps: 0,
                millis: 900,
            },
        ]
    }

    pub fn write(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let (mesh, body_colour) = rigged::read(&data_dir.join(&self.rig))?;
        let colour = match self.slot.as_str() {
            "upper" => [0.45, 0.62, 0.85, 1.0],
            "lower" => [0.62, 0.16, 0.18, 1.0],
            "back" => [0.28, 0.24, 0.42, 1.0],
            _ => [0.86, 0.78, 0.55, 1.0],
        };
        let garment = preview_garment(&mesh, &self.slot);
        let name = format!("Garment_{}", self.slot);
        let glb = glb::encode_scene(&[(&mesh, body_colour, None), (&garment, colour, Some(&name))]);
        let texture = format!(
            "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"64\" height=\"64\">\
             <rect width=\"64\" height=\"64\" fill=\"rgb({},{},{})\"/></svg>",
            (colour[0] * 255.0) as u8,
            (colour[1] * 255.0) as u8,
            (colour[2] * 255.0) as u8
        );
        let artefacts = vec![
            write_file(dir, output_dir, "model", "dressed.glb", GLB, &glb)?,
            write_file(
                dir,
                output_dir,
                "garment",
                "garment.blend",
                "application/octet-stream",
                b"BLENDER (simulated garment)",
            )?,
            write_file(
                dir,
                output_dir,
                "texture",
                "texture.svg",
                "image/svg+xml",
                texture.as_bytes(),
            )?,
        ];
        let mut metadata = Map::new();
        metadata.insert("slot".into(), json!(self.slot));
        metadata.insert("vertices".into(), json!(garment.positions.len()));
        metadata.insert("inside_collider".into(), json!(0));
        metadata.insert("source_rig".into(), json!(self.rig));
        metadata.insert(
            "settings".into(),
            json!({
                "length": self.length, "fullness": self.fullness, "pleats": self.pleats,
                "straps": self.straps, "ease_mm": self.ease_mm, "layer": self.layer,
                "roughness": self.roughness, "sheen": self.sheen,
                "stiffness": self.stiffness, "weight": self.weight,
            }),
        );
        Ok(Output { artefacts, metadata })
    }
}

/// A low-poly shell around the part covered by the garment, in the mock body's space.
fn preview_garment(body: &glb::Mesh, slot: &str) -> glb::Mesh {
    const SIDES: u32 = 24;
    let (min, max) = glb::bounds(&body.positions);
    let height = (max[1] - min[1]).max(0.01);
    let (bottom, top, flare, arc) = match slot {
        "lower" => (0.25, 0.55, 1.18, std::f32::consts::TAU),
        "back" => (0.25, 0.84, 1.12, std::f32::consts::PI),
        "head" => (0.82, 1.01, 1.05, std::f32::consts::TAU),
        _ => (0.56, 0.80, 1.00, std::f32::consts::TAU),
    };
    let centre_x = (min[0] + max[0]) / 2.0;
    let centre_z = (min[2] + max[2]) / 2.0;
    let radius_x = (max[0] - min[0]) * 0.55 + height * 0.01;
    let radius_z = (max[2] - min[2]) * 0.55 + height * 0.01;
    let mut mesh = glb::Mesh::default();
    for side in 0..=SIDES {
        let angle = arc * side as f32 / SIDES as f32;
        let (sin, cos) = angle.sin_cos();
        for (y, scale) in [(bottom, flare), (top, 1.0)] {
            mesh.positions.push([
                centre_x + cos * radius_x * scale,
                min[1] + y * height,
                centre_z - sin * radius_z * scale,
            ]);
            mesh.normals.push([cos, 0.0, -sin]);
        }
    }
    for side in 0..SIDES {
        let i = side * 2;
        mesh.indices.extend([i, i + 2, i + 1, i + 1, i + 2, i + 3]);
    }
    mesh
}

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SimulateParams {
    animation: String,
    garments: Vec<String>,
    #[serde(default)]
    rest_preview: bool,
    #[serde(default = "sixteen")]
    settle: u32,
    pub simulate_failure: Option<SimulatedFailure>,
}

impl SimulateParams {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        existing("animation", &params.animation, data_dir)?;
        if params.garments.is_empty() || params.garments.len() > MAX_GARMENTS {
            return Err(format!("`garments` must hold from 1 to {MAX_GARMENTS} garments"));
        }
        for (n, garment) in params.garments.iter().enumerate() {
            if !garment.ends_with(".blend") {
                return Err(format!("`garments[{n}]` is not a garment written by `cloth.garment`"));
            }
            existing(&format!("garments[{n}]"), garment, data_dir)?;
        }
        if !(4..=60).contains(&params.settle) {
            return Err(format!("`settle` must be from 4 to 60, got {}", params.settle));
        }
        Ok(params)
    }

    pub fn stages(&self) -> Vec<Stage> {
        vec![
            Stage {
                name: "cloth",
                label: "Simulating the cloth",
                steps: 4 * self.garments.len() as u32,
                millis: 1500 + 600 * self.garments.len() as u64,
            },
            Stage { name: "cloth", label: "Writing the clip", steps: 0, millis: 500 },
        ]
    }

    pub fn write(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let (mesh, colour) = rigged::read(&data_dir.join(&self.animation))?;
        let rig = rigged::rig_for(&mesh);
        let clip = rigged::sway(&rig, CLIP_SECONDS, u64::from(default_seed(&self.animation)));
        let dressed = [colour[0] * 0.7, colour[1] * 0.5, colour[2] * 0.9, colour[3]];
        let glb = rigged::encode(&mesh, dressed, &rig, (!self.rest_preview).then_some(&clip));
        let artefacts = vec![write_file(dir, output_dir, "animation", "animation.glb", GLB, &glb)?];
        let mut metadata = Map::new();
        metadata.insert("frames".into(), json!((CLIP_SECONDS * 24.0) as u32));
        metadata.insert("garments".into(), json!(self.garments.len()));
        metadata.insert("settle_frames".into(), json!(2 * self.settle));
        metadata.insert("source_animation".into(), json!(self.animation));
        Ok(Output { artefacts, metadata })
    }
}

fn path(description: &str) -> Value {
    json!({ "type": "string", "description": description })
}

fn unit_schema(default: f64, description: &str) -> Value {
    json!({ "type": "number", "minimum": 0.0, "maximum": 1.0, "default": default,
            "description": description })
}

fn failure() -> Value {
    json!({
        "description": "Mock worker only: make the job fail halfway with this error code.",
        "type": "string",
        "enum": ["out_of_memory", "internal"]
    })
}

pub fn garment_schema() -> Value {
    json!({
        "type": "object",
        "required": ["look", "rig", "slot"],
        "additionalProperties": false,
        "properties": {
            "look": path("Path of the generated 3D model of the garment (GLB): its colours"),
            "rig": path("Path of the rigged GLB the garment is cut for"),
            "pattern": { "type": "string", "default": "", "description": "Versioned garment pattern JSON" },
            "slot": { "type": "string", "enum": SLOTS,
                      "description": "The part of the body the garment covers" },
            "length": unit_schema(0.5, "From the shortest cut of the slot (0) to the longest (1)"),
            "fullness": unit_schema(0.5, "How far the garment flares away from the body"),
            "pleats": { "type": "integer", "minimum": 0, "maximum": 24, "default": 12 },
            "straps": { "type": "boolean", "default": true },
            "ease_mm": { "type": "number", "minimum": 0.0, "maximum": 30.0, "default": 5.0 },
            "layer": { "type": "integer", "minimum": 0, "maximum": 3, "default": 0 },
            "roughness": unit_schema(0.75, "Matte (1) or shiny (0)"),
            "sheen": unit_schema(0.4, "Velvet sheen of the fabric"),
            "stiffness": unit_schema(0.5, "From a soft fabric (0) to a stiff one (1)"),
            "weight": unit_schema(0.5, "From a light fabric (0) to a heavy one (1)"),
            "simulate_failure": failure()
        }
    })
}

pub fn simulate_schema() -> Value {
    json!({
        "type": "object",
        "required": ["animation", "garments"],
        "additionalProperties": false,
        "properties": {
            "animation": path("Path of the clip or rest rig (GLB) to dress"),
            "rest_preview": { "type": "boolean", "default": false },
            "garments": { "type": "array", "items": { "type": "string" }, "minItems": 1,
                          "maxItems": MAX_GARMENTS,
                          "description": "Paths of garments written by `cloth.garment` (.blend)" },
            "settle": { "type": "integer", "minimum": 4, "maximum": 60, "default": 16 },
            "simulate_failure": failure()
        }
    })
}
