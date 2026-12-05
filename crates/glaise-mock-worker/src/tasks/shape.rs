//! `shape.generate`: builds a small vase-like solid of revolution as a GLB file.
//! `shape.export`: builds the same vase again from the "latent" a generation left behind.
//!
//! The vase is faceted (flat shading, one normal per triangle). Its outline and colour come from
//! the seed, so different seeds give visibly different models. The latent of the real worker is
//! what the model sampled; here it is a small JSON file that remembers the seed.

use std::f32::consts::TAU;
use std::io;
use std::path::Path;

use glaise_protocol::common::Artefact;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};

use super::{
    Output, Rng, SimulatedFailure, Stage, artefact_path, default_seed, hsl_to_rgb, safe_relative,
};
use crate::glb::{self, Mesh};

pub const TASK: &str = "shape.generate";
pub const EXPORT_TASK: &str = "shape.export";
pub const MODEL: &str = "trellis-2-4b";

const RESOLUTIONS: [u32; 3] = [512, 1024, 1536];
/// The export presets of the real worker. The vase is the same for both: only the name is kept.
const PRESETS: [&str; 2] = ["all_round", "game"];

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Params {
    /// Path of an image artefact, relative to the data directory.
    image: String,
    #[serde(default = "default_resolution")]
    resolution: u32,
    seed: Option<u32>,
    #[serde(default = "default_preset")]
    preset: String,
    faces: Option<u32>,
    #[serde(default = "yes")]
    normal_map: bool,
    #[serde(default = "yes")]
    straighten: bool,
    #[serde(default = "yes")]
    reproject: bool,
    pub simulate_failure: Option<SimulatedFailure>,
}

fn yes() -> bool {
    true
}

/// The choices about the file change nothing in the simulated model: they are checked, and
/// reported as the real worker reports them.
fn check_faces(faces: Option<u32>) -> Result<(), String> {
    match faces {
        Some(faces) if !(2_000..=500_000).contains(&faces) => {
            Err(format!("`faces` must be between 2000 and 500000, got {faces}"))
        }
        _ => Ok(()),
    }
}

fn report_choices(
    metadata: &mut Map<String, Value>,
    preset: &str,
    faces: Option<u32>,
    normal_map: bool,
    straighten: bool,
    reproject: bool,
) {
    let of_preset = if preset == "game" { 60_000 } else { 500_000 };
    metadata.insert("requested_face_count".into(), json!(faces.unwrap_or(of_preset)));
    metadata.insert("normal_map".into(), json!(normal_map));
    if straighten {
        metadata.insert("yaw_degrees".into(), json!(0.0));
    }
    // The real worker projects the source picture onto the texture and says how it went; the
    // simulated one has no picture to project, and reports the outcome of a good fit.
    let reprojection = if reproject {
        json!({"accepted": true})
    } else {
        json!({"accepted": false, "skipped": "turned_off"})
    };
    metadata.insert("reprojection".into(), reprojection);
}

fn default_resolution() -> u32 {
    1024
}

fn default_preset() -> String {
    PRESETS[0].to_owned()
}

impl Params {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        if !RESOLUTIONS.contains(&params.resolution) {
            return Err(format!(
                "`resolution` must be one of 512, 1024, 1536, got {}",
                params.resolution
            ));
        }
        if !PRESETS.contains(&params.preset.as_str()) {
            return Err(format!("`preset` must be one of all_round, game, got {}", params.preset));
        }
        check_faces(params.faces)?;
        let image = safe_relative(&params.image).map_err(|e| format!("`image`: {e}"))?;
        if !data_dir.join(image).is_file() {
            return Err(format!("`image`: no file `{}` in the data directory", params.image));
        }
        Ok(params)
    }

    pub fn write(&self, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let seed = self.seed.unwrap_or_else(|| default_seed(&self.image));
        let (model, views, mut metadata) = write_vase(seed, dir, output_dir)?;

        let latent = serde_json::to_vec(&Latent { seed, resolution: self.resolution })?;
        std::fs::write(dir.join(LATENT_FILE), &latent)?;
        let latent = Artefact {
            role: "latent".into(),
            path: artefact_path(output_dir, LATENT_FILE),
            media_type: "application/json".into(),
            bytes: latent.len() as u64,
        };

        metadata.insert("seed".into(), json!(seed));
        metadata.insert("resolution".into(), json!(self.resolution));
        metadata.insert("preset".into(), json!(self.preset));
        metadata.insert("source_image".into(), json!(self.image));
        report_choices(
            &mut metadata,
            &self.preset,
            self.faces,
            self.normal_map,
            self.straighten,
            self.reproject,
        );
        Ok(Output { artefacts: vec![model, views, latent], metadata })
    }
}

const LATENT_FILE: &str = "latent.json";

/// What the simulated generation keeps to build its model again.
#[derive(Debug, Serialize, Deserialize)]
struct Latent {
    seed: u32,
    resolution: u32,
}

/// Parameters of `shape.export`.
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ExportParams {
    /// Path of a latent artefact of `shape.generate`, relative to the data directory.
    latent: String,
    #[serde(default = "default_preset")]
    preset: String,
    faces: Option<u32>,
    #[serde(default = "yes")]
    normal_map: bool,
    #[serde(default = "yes")]
    straighten: bool,
    #[serde(default = "yes")]
    reproject: bool,
    pub simulate_failure: Option<SimulatedFailure>,
}

impl ExportParams {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        if !PRESETS.contains(&params.preset.as_str()) {
            return Err(format!("`preset` must be one of all_round, game, got {}", params.preset));
        }
        check_faces(params.faces)?;
        let latent = safe_relative(&params.latent).map_err(|e| format!("`latent`: {e}"))?;
        if !data_dir.join(latent).is_file() {
            return Err(format!("`latent`: no file `{}` in the data directory", params.latent));
        }
        Ok(params)
    }

    pub fn write(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let stored = std::fs::read(data_dir.join(&self.latent))?;
        let latent: Latent = serde_json::from_slice(&stored)
            .map_err(|error| io::Error::new(io::ErrorKind::InvalidData, error))?;
        let (model, views, mut metadata) = write_vase(latent.seed, dir, output_dir)?;
        metadata.insert("resolution".into(), json!(latent.resolution));
        metadata.insert("preset".into(), json!(self.preset));
        metadata.insert("source_latent".into(), json!(self.latent));
        report_choices(
            &mut metadata,
            &self.preset,
            self.faces,
            self.normal_map,
            self.straighten,
            self.reproject,
        );
        Ok(Output { artefacts: vec![model, views], metadata })
    }
}

/// Writes `model.glb` for a seed and the board of its views, as the real worker does. Returns
/// the two artefacts and the facts about the mesh.
pub(super) fn write_vase(
    seed: u32,
    dir: &Path,
    output_dir: &Path,
) -> io::Result<(Artefact, Artefact, Map<String, Value>)> {
    let seed_bits = u64::from(seed);
    let mesh = vase(seed_bits);
    let [r, g, b] = hsl_to_rgb(Rng::new(seed_bits).below(360) as f32, 0.6, 0.55);
    let glb = glb::encode(&mesh, [r, g, b, 1.0]);
    std::fs::write(dir.join("model.glb"), &glb)?;

    let artefact = Artefact {
        role: "model".into(),
        path: artefact_path(output_dir, "model.glb"),
        media_type: "model/gltf-binary".into(),
        bytes: glb.len() as u64,
    };
    let board = views_svg([r, g, b]);
    std::fs::write(dir.join(VIEWS_FILE), &board)?;
    let views = Artefact {
        role: "views".into(),
        path: artefact_path(output_dir, VIEWS_FILE),
        media_type: "image/svg+xml".into(),
        bytes: board.len() as u64,
    };
    let mut metadata = Map::new();
    metadata.insert("vertex_count".into(), json!(mesh.positions.len()));
    metadata.insert("face_count".into(), json!(mesh.indices.len() / 3));
    Ok((artefact, views, metadata))
}

const VIEWS_FILE: &str = "views.svg";
/// The views of the real board, in its order: six with the colours, then the same six in clay.
const VIEW_NAMES: [&str; 6] =
    ["front", "side", "back", "other side", "front, from above", "back, from above"];
const VIEW_TILE: usize = 256;

/// A stand-in for the board of views the real worker draws: the same layout (three columns,
/// the coloured views then the clay ones, each with its name), with one drawn outline of a
/// vase in every view. It is not a picture of the mesh.
fn views_svg(colour: [f32; 3]) -> String {
    let [r, g, b] = colour.map(|channel| (channel.clamp(0.0, 1.0) * 255.0).round() as u8);
    let coloured = format!("#{r:02x}{g:02x}{b:02x}");
    let (width, height) = (3 * VIEW_TILE, 4 * VIEW_TILE);
    let mut svg = format!(
        r##"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}"><rect width="{width}" height="{height}" fill="#ebebeb"/>"##
    );
    for tile in 0..2 * VIEW_NAMES.len() {
        let (x, y) = (tile % 3 * VIEW_TILE, tile / 3 * VIEW_TILE);
        let clay = tile >= VIEW_NAMES.len();
        let name = VIEW_NAMES[tile % VIEW_NAMES.len()];
        let (fill, suffix) = if clay { ("#b4b4b4", " (clay)") } else { (coloured.as_str(), "") };
        svg.push_str(&format!(
            r##"<g transform="translate({x} {y})"><path d="M88 222C56 180 60 124 106 98L106 62L150 62L150 98C196 124 200 180 168 222Z" fill="{fill}"/><text x="10" y="22" font-family="sans-serif" font-size="14" fill="#464646">{name}{suffix}</text></g>"##
        ));
    }
    svg.push_str(r##"<text x="10" y="1016" font-family="sans-serif" font-size="12" fill="#787878">simulated</text></svg>"##);
    svg
}

pub fn export_stages() -> Vec<Stage> {
    vec![
        Stage { name: "decoding", label: "Decoding the model", steps: 0, millis: 600 },
        Stage { name: "meshing", label: "Reducing the mesh", steps: 0, millis: 800 },
        Stage { name: "texturing", label: "Painting the textures", steps: 0, millis: 1000 },
    ]
}

pub fn export_schema() -> Value {
    json!({
        "type": "object",
        "required": ["latent"],
        "additionalProperties": false,
        "properties": {
            "latent": {
                "description": "Path of a latent artefact of `shape.generate`, relative to the data directory.",
                "type": "string"
            },
            "preset": {
                "description": "Size of the file: 500k triangles and 4K textures, or 60k and 2K.",
                "type": "string",
                "enum": PRESETS,
                "default": PRESETS[0]
            },
            "faces": {
                "description": "Number of triangles to aim for. Absent: what the preset says.",
                "type": "integer",
                "minimum": 2000,
                "maximum": 500_000
            },
            "normal_map": {
                "description": "Bake the detail the reduction loses into a normal map.",
                "type": "boolean",
                "default": true
            },
            "straighten": {
                "description": "Turn the model to face the front, by its symmetry.",
                "type": "boolean",
                "default": true
            },
            "reproject": {
                "description": "Project the cut-out source picture onto the texture where it sees the surface well: sharper colours on the side the picture shows.",
                "type": "boolean",
                "default": true
            },
            "simulate_failure": {
                "description": "Mock worker only: make the job fail halfway with this error code.",
                "type": "string",
                "enum": ["out_of_memory", "internal"]
            }
        }
    })
}

pub fn stages() -> Vec<Stage> {
    vec![
        Stage { name: "sampling", label: "Sampling the structure", steps: 25, millis: 4500 },
        Stage { name: "meshing", label: "Extracting the mesh", steps: 0, millis: 1200 },
        Stage { name: "texturing", label: "Painting the textures", steps: 0, millis: 1500 },
    ]
}

pub fn schema() -> Value {
    json!({
        "type": "object",
        "required": ["image"],
        "additionalProperties": false,
        "properties": {
            "image": {
                "description": "Path of an image artefact, relative to the data directory.",
                "type": "string"
            },
            "resolution": { "type": "integer", "enum": RESOLUTIONS, "default": 1024 },
            "seed": { "type": "integer", "minimum": 0, "maximum": u32::MAX },
            "preset": {
                "description": "Size of the file: 500k triangles and 4K textures, or 60k and 2K.",
                "type": "string",
                "enum": PRESETS,
                "default": PRESETS[0]
            },
            "faces": {
                "description": "Number of triangles to aim for. Absent: what the preset says.",
                "type": "integer",
                "minimum": 2000,
                "maximum": 500_000
            },
            "normal_map": {
                "description": "Bake the detail the reduction loses into a normal map.",
                "type": "boolean",
                "default": true
            },
            "straighten": {
                "description": "Turn the model to face the front, by its symmetry.",
                "type": "boolean",
                "default": true
            },
            "reproject": {
                "description": "Project the cut-out source picture onto the texture where it sees the surface well: sharper colours on the side the picture shows.",
                "type": "boolean",
                "default": true
            },
            "simulate_failure": {
                "description": "Mock worker only: make the job fail halfway with this error code.",
                "type": "string",
                "enum": ["out_of_memory", "internal"]
            }
        }
    })
}

/// A vase standing on `y = 0`, 12 to 16 sides, closed at the bottom and open at the top.
fn vase(seed: u64) -> Mesh {
    let mut rng = Rng::new(seed);
    let sides = 12 + rng.below(5);
    let belly = 0.55 + 0.2 * rng.unit();
    let neck = 0.2 + 0.1 * rng.unit();
    // (height, radius) of each ring, from the foot to the lip.
    let rings = [
        (0.0, 0.7 * belly),
        (0.05, 0.85 * belly),
        (0.35, belly),
        (0.7, 0.7 * belly),
        (0.95, neck),
        (1.15, neck),
        (1.25, neck * 1.4),
    ];
    let point = |ring: usize, side: u32| {
        let (y, r) = rings[ring];
        let angle = TAU * side as f32 / sides as f32;
        [r * angle.cos(), y, r * angle.sin()]
    };

    let mut mesh = Mesh::default();
    for side in 0..sides {
        let next = (side + 1) % sides;
        // Foot: a triangle fan facing down.
        triangle(&mut mesh, [0.0, 0.0, 0.0], point(0, side), point(0, next));
        for ring in 0..rings.len() - 1 {
            let (a, b) = (point(ring, side), point(ring + 1, side));
            let (c, d) = (point(ring, next), point(ring + 1, next));
            triangle(&mut mesh, a, b, c);
            triangle(&mut mesh, c, b, d);
        }
    }
    mesh
}

/// Add one flat-shaded triangle, with the normal taken from its winding (counter-clockwise).
fn triangle(mesh: &mut Mesh, a: [f32; 3], b: [f32; 3], c: [f32; 3]) {
    let normal = normalise(cross(sub(b, a), sub(c, a)));
    let first = mesh.positions.len() as u32;
    mesh.positions.extend([a, b, c]);
    mesh.normals.extend([normal; 3]);
    mesh.indices.extend([first, first + 1, first + 2]);
}

fn sub(a: [f32; 3], b: [f32; 3]) -> [f32; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

fn cross(a: [f32; 3], b: [f32; 3]) -> [f32; 3] {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}

fn normalise(v: [f32; 3]) -> [f32; 3] {
    let length = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
    if length == 0.0 { [0.0, 1.0, 0.0] } else { [v[0] / length, v[1] / length, v[2] / length] }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn vase_is_valid_and_deterministic() {
        let mesh = vase(5);
        assert_eq!(mesh.positions.len(), mesh.normals.len());
        assert_eq!(mesh.indices.len(), mesh.positions.len());
        assert!(mesh.indices.iter().all(|&i| (i as usize) < mesh.positions.len()));
        assert_eq!(mesh.positions, vase(5).positions);
    }

    #[test]
    fn sides_face_outwards_and_the_foot_faces_down() {
        let mesh = vase(9);
        // The first triangle is the foot; the second is the first band of the side.
        assert!(mesh.normals[0][1] < -0.99);
        let n = mesh.normals[3];
        let p = mesh.positions[3];
        assert!(n[0] * p[0] + n[2] * p[2] > 0.0);
    }

    #[test]
    fn parse_checks_resolution_and_image() {
        let dir = std::env::temp_dir();
        assert!(Params::parse(&json!({"image": "x.png", "resolution": 100}), &dir).is_err());
        assert!(Params::parse(&json!({"image": "../x.png"}), &dir).is_err());
        assert!(Params::parse(&json!({"image": "definitely-missing.png"}), &dir).is_err());
    }

    #[test]
    fn the_projection_of_the_picture_is_on_unless_turned_off_and_reported() {
        let dir = tempfile::tempdir().unwrap();
        std::fs::write(dir.path().join("in.png"), b"png").unwrap();
        let output = dir.path().join("jobs").join("j");
        std::fs::create_dir_all(&output).unwrap();
        for (given, expected) in [
            (json!({"image": "in.png"}), json!({"accepted": true})),
            (
                json!({"image": "in.png", "reproject": false}),
                json!({"accepted": false, "skipped": "turned_off"}),
            ),
        ] {
            let params = Params::parse(&given, dir.path()).unwrap();
            let written = params.write(&output, Path::new("jobs/j")).unwrap();
            assert_eq!(written.metadata["reprojection"], expected);
            let latent = written.artefacts.iter().find(|a| a.role == "latent").unwrap();
            let again = ExportParams::parse(
                &json!({"latent": latent.path, "reproject": given.get("reproject").unwrap_or(&json!(true))}),
                dir.path(),
            )
            .unwrap();
            let exported = again.write(dir.path(), &output, Path::new("jobs/j")).unwrap();
            assert_eq!(exported.metadata["reprojection"], expected);
        }
        let refused = Params::parse(&json!({"image": "in.png", "reproject": "yes"}), dir.path());
        assert!(refused.is_err_and(|message| message.contains("boolean")));
        for schema in [schema(), export_schema()] {
            assert_eq!(schema["properties"]["reproject"]["default"], json!(true));
        }
    }

    #[test]
    fn parse_checks_the_preset_before_looking_for_the_image() {
        let dir = std::env::temp_dir();
        let refused = Params::parse(&json!({"image": "x.png", "preset": "film"}), &dir);
        assert!(refused.is_err_and(|message| message.contains("`preset`")));
    }
}
