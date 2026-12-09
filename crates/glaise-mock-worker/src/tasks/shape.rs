//! `shape.generate`: builds a small vase-like solid of revolution as a GLB file.
//! `shape.export`: builds the same vase again from the "latent" a generation left behind.
//!
//! The vase is faceted (flat shading, one normal per triangle). Its outline and colour come from
//! the seed, so different seeds give visibly different models. The latent of the real worker is
//! what the model sampled; here it is a small JSON file that remembers the seed.

use std::f32::consts::TAU;
use std::io;
use std::path::Path;

use glaise_protocol::common::{Artefact, ErrorCode, ErrorInfo};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};

use super::{
    Output, Rng, SimulatedFailure, Stage, artefact_path, default_seed, hsl_to_rgb, safe_relative,
};
use crate::glb::{self, Mesh};

pub const TASK: &str = "shape.generate";
pub const EXPORT_TASK: &str = "shape.export";
pub const MODEL: &str = "trellis-2-4b";
pub const GLAISE_RASTERISER: &str = "glaise";
pub const NVDIFFRAST: &str = "nvdiffrast";

const RASTERISERS: [&str; 2] = [GLAISE_RASTERISER, NVDIFFRAST];
const RESOLUTIONS: [u32; 3] = [512, 1024, 1536];
/// The export presets of the real worker. The vase is the same for both: only the name is kept.
const PRESETS: [&str; 2] = ["all_round", "game"];
/// The bounds of the face budget and of the fine settings, the real worker's.
const MIN_FACES: u32 = 2_000;
const MAX_FACES: u32 = 4_000_000;
const TEXTURE_SIZES: [u32; 3] = [1024, 2048, 4096];
const MAX_SMOOTHING: u32 = 40;
const MAX_LOOSE_PIECES: f64 = 0.02;
const SIMULATED_OPEN_EDGES: u32 = 84;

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
    texture_size: Option<u32>,
    #[serde(default)]
    smoothing: u32,
    #[serde(default)]
    sharpness: f64,
    #[serde(default)]
    crisp_metal: bool,
    #[serde(default = "yes")]
    remove_hidden_walls: bool,
    #[serde(default = "default_loose_pieces")]
    loose_pieces: f64,
    #[serde(default)]
    close_openings: bool,
    #[serde(default = "default_rasteriser")]
    rasteriser: String,
    geometry_steps: Option<u32>,
    geometry_guidance: Option<f64>,
    pub simulate_failure: Option<SimulatedFailure>,
}

fn yes() -> bool {
    true
}

fn default_loose_pieces() -> f64 {
    0.001
}

pub(super) fn default_rasteriser() -> String {
    GLAISE_RASTERISER.into()
}

pub(super) fn check_rasteriser(id: &str) -> Result<(), String> {
    if RASTERISERS.contains(&id) {
        Ok(())
    } else {
        Err(format!("`rasteriser` must be one of {RASTERISERS:?}, got {id}"))
    }
}

pub(super) fn rasteriser_schema() -> Value {
    json!({
        "type": "string",
        "enum": RASTERISERS,
        "default": GLAISE_RASTERISER,
        "description": "What draws the textures and the views of the job: the bake, the projection of the picture and a repaint's views. `glaise` is the worker's own rasteriser; `nvdiffrast` must first be downloaded from the Models window, and forbids commercial use of the result."
    })
}

/// As in the real worker (ADR 0057): a job that asks for nvdiffrast before it is downloaded
/// fails at once with `model_missing`.
pub(crate) fn rasteriser_refusal(data_dir: &Path, rasteriser: &str) -> Option<ErrorInfo> {
    (rasteriser == NVDIFFRAST && !crate::files::complete(data_dir, NVDIFFRAST)).then(|| {
        ErrorInfo::new(
            ErrorCode::ModelMissing,
            "Download nvdiffrast in the Models window after accepting its licence (research and \
             evaluation only), or choose the Glaise3D rasteriser.",
        )
    })
}

/// The choices about the file change nothing in the simulated model: they are checked, and
/// reported as the real worker reports them.
fn check_faces(faces: Option<u32>) -> Result<(), String> {
    match faces {
        Some(faces) if !(MIN_FACES..=MAX_FACES).contains(&faces) => {
            Err(format!("`faces` must be between {MIN_FACES} and {MAX_FACES}, got {faces}"))
        }
        _ => Ok(()),
    }
}

/// The fine settings of the file: neutral when absent, bounded as in the real worker.
#[derive(Debug, Clone, Copy)]
struct Fine {
    texture_size: Option<u32>,
    smoothing: u32,
    sharpness: f64,
    crisp_metal: bool,
    remove_hidden_walls: bool,
    loose_pieces: f64,
    close_openings: bool,
}

impl Fine {
    fn check(&self) -> Result<(), String> {
        match self.texture_size {
            Some(size) if !TEXTURE_SIZES.contains(&size) => {
                return Err(format!("`texture_size` must be one of {TEXTURE_SIZES:?}, got {size}"));
            }
            _ => {}
        }
        if self.smoothing > MAX_SMOOTHING {
            let got = self.smoothing;
            return Err(format!("`smoothing` must be at most {MAX_SMOOTHING}, got {got}"));
        }
        if !(0.0..=1.0).contains(&self.sharpness) {
            return Err(format!("`sharpness` must be between 0 and 1, got {}", self.sharpness));
        }
        if !(0.0..=MAX_LOOSE_PIECES).contains(&self.loose_pieces) {
            return Err(format!(
                "`loose_pieces` must be between 0 and {MAX_LOOSE_PIECES}, got {}",
                self.loose_pieces
            ));
        }
        Ok(())
    }

    fn report(&self, metadata: &mut Map<String, Value>, preset: &str) {
        let of_preset = if preset == "game" { 2048 } else { 4096 };
        metadata.insert("texture_size".into(), json!(self.texture_size.unwrap_or(of_preset)));
        metadata.insert("smoothing".into(), json!(self.smoothing));
        metadata.insert("sharpness".into(), json!(self.sharpness));
        metadata.insert("crisp_metal".into(), json!(self.crisp_metal));
        metadata.insert("remove_hidden_walls".into(), json!(self.remove_hidden_walls));
        metadata.insert("loose_pieces".into(), json!(self.loose_pieces));
        metadata.insert("close_openings".into(), json!(self.close_openings));
        let open_edges = if self.remove_hidden_walls {
            metadata.insert("hidden_face_count".into(), metadata["face_count"].clone());
            SIMULATED_OPEN_EDGES
        } else {
            0
        };
        if self.close_openings {
            metadata.insert("closing_face_count".into(), json!(open_edges));
        }
        metadata.insert(
            "open_edge_count".into(),
            json!(if self.close_openings { 0 } else { open_edges }),
        );
    }
}

/// The sampling of the geometry, a setting of a generation only.
fn check_geometry(steps: Option<u32>, guidance: Option<f64>) -> Result<(), String> {
    match steps {
        Some(steps) if !(4..=50).contains(&steps) => {
            return Err(format!("`geometry_steps` must be between 4 and 50, got {steps}"));
        }
        _ => {}
    }
    match guidance {
        Some(guidance) if !(1.0..=12.0).contains(&guidance) => {
            Err(format!("`geometry_guidance` must be between 1 and 12, got {guidance}"))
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
    fn fine(&self) -> Fine {
        Fine {
            texture_size: self.texture_size,
            smoothing: self.smoothing,
            sharpness: self.sharpness,
            crisp_metal: self.crisp_metal,
            remove_hidden_walls: self.remove_hidden_walls,
            loose_pieces: self.loose_pieces,
            close_openings: self.close_openings,
        }
    }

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
        params.fine().check()?;
        check_rasteriser(&params.rasteriser)?;
        check_geometry(params.geometry_steps, params.geometry_guidance)?;
        let image = safe_relative(&params.image).map_err(|e| format!("`image`: {e}"))?;
        if !data_dir.join(image).is_file() {
            return Err(format!("`image`: no file `{}` in the data directory", params.image));
        }
        Ok(params)
    }

    pub fn refusal(&self, data_dir: &Path) -> Option<ErrorInfo> {
        rasteriser_refusal(data_dir, &self.rasteriser)
    }

    pub fn write(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let seed = self.seed.unwrap_or_else(|| default_seed(&self.image));
        let (model, views, mut metadata) = write_vase(seed, dir, output_dir)?;
        // The real worker keeps the cut-out picture beside the latent; the simulated one has
        // nothing to cut out and keeps the picture as it came.
        let cut_out = keep_cut_out(&data_dir.join(&self.image), dir, output_dir)?;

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
        metadata.insert("rasteriser".into(), json!(self.rasteriser));
        report_choices(
            &mut metadata,
            &self.preset,
            self.faces,
            self.normal_map,
            self.straighten,
            self.reproject,
        );
        self.fine().report(&mut metadata, &self.preset);
        Ok(Output { artefacts: vec![model, views, latent, cut_out], metadata })
    }
}

/// The name of the kept cut-out picture, with the extension of the picture it was made from.
const CUT_OUT_STEM: &str = "cut_out";

/// Copies `picture` into the job's folder as its cut-out, and describes the artefact.
///
/// Every task that writes a model does it, as the real worker (ADR 0060): the step after it is
/// given the picture by its role, or reads it beside the model.
pub(super) fn keep_cut_out(picture: &Path, dir: &Path, output_dir: &Path) -> io::Result<Artefact> {
    let extension = picture.extension().and_then(|e| e.to_str()).unwrap_or("png");
    let media_type = match extension {
        "svg" => "image/svg+xml",
        "jpg" | "jpeg" => "image/jpeg",
        "webp" => "image/webp",
        _ => "image/png",
    };
    let name = format!("{CUT_OUT_STEM}.{extension}");
    let target = dir.join(&name);
    // A test may export into the folder of its generation: a file is not copied onto itself.
    let same = std::fs::canonicalize(picture).ok() == std::fs::canonicalize(&target).ok();
    let bytes =
        if same { std::fs::metadata(&target)?.len() } else { std::fs::copy(picture, &target)? };
    Ok(Artefact {
        role: "cut_out".into(),
        path: artefact_path(output_dir, &name),
        media_type: media_type.into(),
        bytes,
    })
}

/// The cut-out kept beside a latent or a model, if there is one.
pub(super) fn cut_out_beside(latent: &Path) -> Option<std::path::PathBuf> {
    let folder = latent.parent()?;
    std::fs::read_dir(folder).ok()?.flatten().map(|entry| entry.path()).find(|path| {
        path.file_stem().and_then(|stem| stem.to_str()) == Some(CUT_OUT_STEM) && path.is_file()
    })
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
    texture_size: Option<u32>,
    #[serde(default)]
    smoothing: u32,
    #[serde(default)]
    sharpness: f64,
    #[serde(default)]
    crisp_metal: bool,
    #[serde(default = "yes")]
    remove_hidden_walls: bool,
    #[serde(default = "default_loose_pieces")]
    loose_pieces: f64,
    #[serde(default)]
    close_openings: bool,
    #[serde(default = "default_rasteriser")]
    rasteriser: String,
    pub simulate_failure: Option<SimulatedFailure>,
}

impl ExportParams {
    fn fine(&self) -> Fine {
        Fine {
            texture_size: self.texture_size,
            smoothing: self.smoothing,
            sharpness: self.sharpness,
            crisp_metal: self.crisp_metal,
            remove_hidden_walls: self.remove_hidden_walls,
            loose_pieces: self.loose_pieces,
            close_openings: self.close_openings,
        }
    }

    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        if !PRESETS.contains(&params.preset.as_str()) {
            return Err(format!("`preset` must be one of all_round, game, got {}", params.preset));
        }
        check_faces(params.faces)?;
        params.fine().check()?;
        check_rasteriser(&params.rasteriser)?;
        let latent = safe_relative(&params.latent).map_err(|e| format!("`latent`: {e}"))?;
        if !data_dir.join(latent).is_file() {
            return Err(format!("`latent`: no file `{}` in the data directory", params.latent));
        }
        Ok(params)
    }

    pub fn refusal(&self, data_dir: &Path) -> Option<ErrorInfo> {
        rasteriser_refusal(data_dir, &self.rasteriser)
    }

    pub fn write(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let stored = std::fs::read(data_dir.join(&self.latent))?;
        let latent: Latent = serde_json::from_slice(&stored)
            .map_err(|error| io::Error::new(io::ErrorKind::InvalidData, error))?;
        let (model, views, mut metadata) = write_vase(latent.seed, dir, output_dir)?;
        metadata.insert("resolution".into(), json!(latent.resolution));
        metadata.insert("preset".into(), json!(self.preset));
        metadata.insert("source_latent".into(), json!(self.latent));
        metadata.insert("rasteriser".into(), json!(self.rasteriser));
        report_choices(
            &mut metadata,
            &self.preset,
            self.faces,
            self.normal_map,
            self.straighten,
            self.reproject,
        );
        self.fine().report(&mut metadata, &self.preset);
        let mut artefacts = vec![model, views];
        // An export hands the cut-out on, so that a step after it can project or paint from it.
        if let Some(cut_out) = cut_out_beside(&data_dir.join(&self.latent)) {
            artefacts.push(keep_cut_out(&cut_out, dir, output_dir)?);
        }
        Ok(Output { artefacts, metadata })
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

pub(super) const VIEWS_FILE: &str = "views.svg";
/// The views of the real board, in its order: six with the colours, then the same six in clay.
const VIEW_NAMES: [&str; 6] =
    ["front", "side", "back", "other side", "front, from above", "back, from above"];
const VIEW_TILE: usize = 256;

/// A stand-in for the board of views the real worker draws: the same layout (three columns,
/// the coloured views then the clay ones, each with its name), with one drawn outline of a
/// vase in every view. It is not a picture of the mesh.
pub(super) fn views_svg(colour: [f32; 3]) -> String {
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
            "rasteriser": rasteriser_schema(),
            "preset": {
                "description": "Size of the file: 500k triangles and 4K textures, or 60k and 2K.",
                "type": "string",
                "enum": PRESETS,
                "default": PRESETS[0]
            },
            "faces": {
                "description": "Number of triangles to aim for. Absent: what the preset says.",
                "type": "integer",
                "minimum": MIN_FACES,
                "maximum": MAX_FACES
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
            "texture_size": {
                "description": "Side of the square textures, in texels. Absent: what the preset says.",
                "type": "integer",
                "enum": TEXTURE_SIZES
            },
            "smoothing": {
                "description": "Smoothing passes on the mesh: they remove the grain of the voxels.",
                "type": "integer",
                "minimum": 0,
                "maximum": MAX_SMOOTHING,
                "default": 0
            },
            "sharpness": {
                "description": "Strength of the sharpening of the base colour texture. 0 leaves it as it is.",
                "type": "number",
                "minimum": 0.0,
                "maximum": 1.0,
                "default": 0.0
            },
            "crisp_metal": {
                "description": "Push an undecided metal map to metal or not metal: stylised subjects stop shining like chrome.",
                "type": "boolean",
                "default": false
            },
            "remove_hidden_walls": {
                "description": "Remove the triangles no camera around the model can see (the inner skin, what clothes cover): about half of them, which the visible surface then gets.",
                "type": "boolean",
                "default": true
            },
            "loose_pieces": {
                "description": "Loose pieces smaller than this share of the surface are removed. 0 removes only dust.",
                "type": "number",
                "minimum": 0.0,
                "maximum": MAX_LOOSE_PIECES,
                "default": default_loose_pieces()
            },
            "close_openings": {
                "description": "Fill every opening left in the mesh, whatever its size: for a rig or a print. What is seen of the model does not change.",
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
            "rasteriser": rasteriser_schema(),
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
                "minimum": MIN_FACES,
                "maximum": MAX_FACES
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
            "texture_size": {
                "description": "Side of the square textures, in texels. Absent: what the preset says.",
                "type": "integer",
                "enum": TEXTURE_SIZES
            },
            "smoothing": {
                "description": "Smoothing passes on the mesh: they remove the grain of the voxels.",
                "type": "integer",
                "minimum": 0,
                "maximum": MAX_SMOOTHING,
                "default": 0
            },
            "sharpness": {
                "description": "Strength of the sharpening of the base colour texture. 0 leaves it as it is.",
                "type": "number",
                "minimum": 0.0,
                "maximum": 1.0,
                "default": 0.0
            },
            "crisp_metal": {
                "description": "Push an undecided metal map to metal or not metal: stylised subjects stop shining like chrome.",
                "type": "boolean",
                "default": false
            },
            "remove_hidden_walls": {
                "description": "Remove the triangles no camera around the model can see (the inner skin, what clothes cover): about half of them, which the visible surface then gets.",
                "type": "boolean",
                "default": true
            },
            "loose_pieces": {
                "description": "Loose pieces smaller than this share of the surface are removed. 0 removes only dust.",
                "type": "number",
                "minimum": 0.0,
                "maximum": MAX_LOOSE_PIECES,
                "default": default_loose_pieces()
            },
            "close_openings": {
                "description": "Fill every opening left in the mesh, whatever its size: for a rig or a print. What is seen of the model does not change.",
                "type": "boolean",
                "default": false
            },
            "geometry_steps": {
                "description": "Sampling steps of the geometry. Absent: the model's own count (12).",
                "type": "integer",
                "minimum": 4,
                "maximum": 50
            },
            "geometry_guidance": {
                "description": "How closely the geometry follows the picture. Absent: the model's (7.5).",
                "type": "number",
                "minimum": 1.0,
                "maximum": 12.0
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
pub(super) fn vase(seed: u64) -> Mesh {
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
    fn both_tasks_advertise_validate_and_report_the_rasteriser() {
        let dir = tempfile::tempdir().unwrap();
        let output_dir = Path::new("jobs/j");
        let output = dir.path().join(output_dir);
        std::fs::create_dir_all(&output).unwrap();
        std::fs::write(dir.path().join("in.png"), b"x").unwrap();

        for schema in [schema(), export_schema()] {
            let field = &schema["properties"]["rasteriser"];
            assert_eq!(field["enum"], json!(["glaise", "nvdiffrast"]));
            assert_eq!(field["default"], "glaise");
        }

        for (settings, expected) in
            [(json!({}), "glaise"), (json!({"rasteriser": "nvdiffrast"}), "nvdiffrast")]
        {
            let mut generate = settings.clone();
            generate["image"] = json!("in.png");
            let generated = Params::parse(&generate, dir.path())
                .unwrap()
                .write(dir.path(), &output, output_dir)
                .unwrap();
            assert_eq!(generated.metadata["rasteriser"], expected);

            let mut export = settings;
            export["latent"] = json!(output_dir.join(LATENT_FILE));
            let exported = ExportParams::parse(&export, dir.path())
                .unwrap()
                .write(dir.path(), &output, output_dir)
                .unwrap();
            assert_eq!(exported.metadata["rasteriser"], expected);
        }

        let generate = json!({"image": "in.png", "rasteriser": "unknown"});
        let export = json!({"latent": output_dir.join(LATENT_FILE), "rasteriser": "unknown"});
        assert!(Params::parse(&generate, dir.path()).unwrap_err().contains("`rasteriser`"));
        assert!(ExportParams::parse(&export, dir.path()).unwrap_err().contains("`rasteriser`"));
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
            let written = params.write(dir.path(), &output, Path::new("jobs/j")).unwrap();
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
    fn a_generation_keeps_its_cut_out_and_an_export_hands_it_on() {
        let dir = tempfile::tempdir().unwrap();
        std::fs::write(dir.path().join("in.svg"), b"<svg/>").unwrap();
        for job in ["g", "e"] {
            std::fs::create_dir_all(dir.path().join("jobs").join(job)).unwrap();
        }
        let generation = Path::new("jobs/g");
        let params = Params::parse(&json!({"image": "in.svg"}), dir.path()).unwrap();
        let generated = params.write(dir.path(), &dir.path().join(generation), generation).unwrap();
        let cut_out = generated.artefacts.iter().find(|a| a.role == "cut_out").unwrap();
        assert_eq!(cut_out.path, "jobs/g/cut_out.svg");
        assert_eq!(cut_out.media_type, "image/svg+xml");

        let latent = generated.artefacts.iter().find(|a| a.role == "latent").unwrap();
        let export = ExportParams::parse(&json!({"latent": latent.path}), dir.path()).unwrap();
        let exported = export.write(dir.path(), &dir.path().join("jobs/e"), Path::new("jobs/e"));
        let handed = exported.unwrap().artefacts.into_iter().find(|a| a.role == "cut_out");
        assert_eq!(handed.map(|a| (a.path, a.bytes)), Some(("jobs/e/cut_out.svg".into(), 6)));
    }

    #[test]
    fn the_fine_settings_are_bounded_and_reported() {
        let dir = tempfile::tempdir().unwrap();
        std::fs::write(dir.path().join("in.png"), b"x").unwrap();
        for bad in [
            json!({"image": "in.png", "texture_size": 3000}),
            json!({"image": "in.png", "smoothing": 41}),
            json!({"image": "in.png", "sharpness": 1.5}),
            json!({"image": "in.png", "geometry_steps": 3}),
            json!({"image": "in.png", "geometry_guidance": 0.5}),
            json!({"image": "in.png", "faces": MAX_FACES + 1}),
        ] {
            assert!(Params::parse(&bad, dir.path()).is_err(), "{bad} should be refused");
        }
        let fine = json!({
            "image": "in.png", "preset": "game", "texture_size": 1024, "smoothing": 8,
            "sharpness": 0.5, "crisp_metal": true, "geometry_steps": 25, "faces": MAX_FACES
        });
        let params = Params::parse(&fine, dir.path()).unwrap();
        let metadata = params.write(dir.path(), dir.path(), Path::new("jobs/j")).unwrap().metadata;
        assert_eq!(metadata["texture_size"], 1024);
        assert_eq!(metadata["smoothing"], 8);
        assert_eq!(metadata["crisp_metal"], true);
        let plain = Params::parse(&json!({"image": "in.png", "preset": "game"}), dir.path());
        let metadata =
            plain.unwrap().write(dir.path(), dir.path(), Path::new("jobs/j")).unwrap().metadata;
        assert_eq!(metadata["texture_size"], 2048);
        assert_eq!(metadata["sharpness"], 0.0);
    }

    #[test]
    fn both_tasks_report_the_cleaning_settings_and_counts() {
        let dir = tempfile::tempdir().unwrap();
        std::fs::write(dir.path().join("in.png"), b"x").unwrap();
        let output_dir = Path::new("jobs/j");
        let output = dir.path().join(output_dir);
        std::fs::create_dir_all(&output).unwrap();
        for (settings, remove, loose, close, open, closing) in [
            (json!({}), true, 0.001, false, 84, None),
            (json!({"remove_hidden_walls": false, "loose_pieces": 0}), false, 0.0, false, 0, None),
            (json!({"close_openings": true, "loose_pieces": 0.02}), true, 0.02, true, 0, Some(84)),
            (
                json!({"remove_hidden_walls": false, "loose_pieces": 0.01, "close_openings": true}),
                false,
                0.01,
                true,
                0,
                Some(0),
            ),
        ] {
            let mut generate = settings.clone();
            generate["image"] = json!("in.png");
            let params = Params::parse(&generate, dir.path()).unwrap();
            let generated = params.write(dir.path(), &output, output_dir).unwrap();
            let mut export = settings;
            export["latent"] = json!(output_dir.join(LATENT_FILE));
            let params = ExportParams::parse(&export, dir.path()).unwrap();
            let exported = params.write(dir.path(), &output, output_dir).unwrap();

            for metadata in [generated.metadata, exported.metadata] {
                assert_eq!(metadata["remove_hidden_walls"], remove);
                assert_eq!(metadata["loose_pieces"], loose);
                assert_eq!(metadata["close_openings"], close);
                assert_eq!(metadata["open_edge_count"], open);
                assert_eq!(
                    metadata.get("hidden_face_count"),
                    remove.then_some(&metadata["face_count"])
                );
                let closing = closing.map(|count| json!(count));
                assert_eq!(metadata.get("closing_face_count"), closing.as_ref());
            }
        }
    }

    #[test]
    fn both_tasks_refuse_a_loose_piece_share_outside_the_bounds() {
        let dir = tempfile::tempdir().unwrap();
        for share in [-0.001, 0.021] {
            let generate = json!({"image": "in.png", "loose_pieces": share});
            let export = json!({"latent": "latent.json", "loose_pieces": share});
            let expected = format!("`loose_pieces` must be between 0 and 0.02, got {share}");
            assert_eq!(Params::parse(&generate, dir.path()).unwrap_err(), expected);
            assert_eq!(ExportParams::parse(&export, dir.path()).unwrap_err(), expected);
        }
    }

    #[test]
    fn parse_checks_the_preset_before_looking_for_the_image() {
        let dir = std::env::temp_dir();
        let refused = Params::parse(&json!({"image": "x.png", "preset": "film"}), &dir);
        assert!(refused.is_err_and(|message| message.contains("`preset`")));
    }
}
