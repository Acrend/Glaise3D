//! `shape.repaint`: paints a finished model again from the picture it was made from.
//!
//! The real worker has UltraTex or MV-Adapter paint six views and lays them on the UV layout.
//! Here the mesh of the source GLB is kept and written again in a new colour that the seed
//! picks, next to a board of views and a small canvas that stands for the six painted views.
//!
//! Like UniMate, UltraTex requires accepting its non-commercial licence before downloading it
//! from the Models window (ADR 0049). A repaint fails with `model_missing` if its painter's
//! files are absent.

use std::io;
use std::path::Path;

use glaise_protocol::common::{ErrorCode, ErrorInfo};
use serde::Deserialize;
use serde_json::{Map, Value, json};

use super::rig::write_file;
use super::shape::{
    VIEWS_FILE, check_rasteriser, default_rasteriser, keep_cut_out, rasteriser_schema, views_svg,
};
use super::{Output, Rng, SimulatedFailure, Stage, default_seed, hsl_to_rgb, safe_relative};
use crate::{glb, rigged};

pub const TASK: &str = "shape.repaint";
pub const MODEL: &str = "ultratex";
pub const MV_ADAPTER: &str = "mv-adapter";

/// Steps of the painting stage: the base colour, then as many again for metalness and roughness.
const COLOUR_STEPS: u32 = 8;
const TEXTURE_SIZE: u32 = 2048;
/// The sides each painter paints its six views at, in pixels, its usual one first: those of the
/// real worker.
const ULTRATEX_SIDES: [u32; 3] = [1024, 1536, 2048];
const MV_ADAPTER_SIDES: [u32; 2] = [768, 1024];
/// The canvas of the six painted views: two columns, three rows.
const TILE: usize = 64;

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Params {
    /// Path of the GLB to paint again, relative to the data directory.
    source_model: String,
    /// Path of the picture the model was made from, relative to the data directory.
    source_picture: String,
    #[serde(default = "default_model")]
    model: String,
    #[serde(default = "yes")]
    materials: bool,
    #[serde(default = "yes")]
    reproject: bool,
    /// Side of the six painted views, in pixels. Absent: the painter's usual one.
    view_size: Option<u32>,
    seed: Option<u32>,
    #[serde(default = "default_rasteriser")]
    rasteriser: String,
    pub simulate_failure: Option<SimulatedFailure>,
}

fn yes() -> bool {
    true
}

fn default_model() -> String {
    MODEL.into()
}

impl Params {
    pub fn parse(value: &Value, data_dir: &Path, model: Option<&str>) -> Result<Self, String> {
        let mut params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        if let Some(model) = model {
            params.model = model.into();
        }
        if !matches!(params.model.as_str(), MODEL | MV_ADAPTER) {
            return Err(format!("unknown repaint model {:?}", params.model));
        }
        check_rasteriser(&params.rasteriser)?;
        if let Some(asked) = params.view_size
            && !params.sides().contains(&asked)
        {
            return Err(format!(
                "`view_size`: this painter paints views of {:?} pixels, not {asked}",
                params.sides()
            ));
        }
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

    /// The reason not to start at all: the selected painter's files are missing, or nvdiffrast is
    /// asked for before it was downloaded.
    pub fn refusal(&self, data_dir: &Path) -> Option<ErrorInfo> {
        if let Some(refusal) = super::shape::rasteriser_refusal(data_dir, &self.rasteriser) {
            return Some(refusal);
        }
        (!crate::files::complete(data_dir, &self.model)).then(|| {
            let message = if self.model == MV_ADAPTER {
                "Download MV-Adapter in the Models window."
            } else {
                "Download UltraTex in the Models window after accepting its non-commercial licence."
            };
            ErrorInfo::new(ErrorCode::ModelMissing, message)
        })
    }

    /// The sides the chosen painter paints at, its usual one first.
    fn sides(&self) -> &'static [u32] {
        if self.model == MV_ADAPTER { &MV_ADAPTER_SIDES } else { &ULTRATEX_SIDES }
    }

    fn paints_materials(&self) -> bool {
        self.model == MODEL && self.materials
    }

    pub fn stages(&self) -> Vec<Stage> {
        let steps = if self.paints_materials() { 2 * COLOUR_STEPS } else { COLOUR_STEPS };
        vec![
            Stage { name: "preparing", label: "Cutting out the picture", steps: 0, millis: 700 },
            Stage {
                name: "painting",
                label: "Painting the six sides",
                steps,
                millis: 400 * u64::from(steps),
            },
            Stage {
                name: "baking",
                label: "Laying the views on the model",
                steps: 0,
                millis: 1000,
            },
            Stage { name: "writing", label: "Writing the model", steps: 0, millis: 500 },
        ]
    }

    pub fn write(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let (mesh, _) = rigged::read(&data_dir.join(&self.source_model))?;
        let seed = self.seed.unwrap_or_else(|| default_seed(&self.source_model));
        let mut rng = Rng::new(u64::from(seed));
        let hue = rng.below(360) as f32;
        let [r, g, b] = hsl_to_rgb(hue, 0.6, 0.55);

        let model = glb::encode(&mesh, [r, g, b, 1.0]);
        let board = views_svg([r, g, b]);
        let painted = painted_png(hue);
        let artefacts = vec![
            write_file(dir, output_dir, "model", "model.glb", "model/gltf-binary", &model)?,
            write_file(dir, output_dir, "views", VIEWS_FILE, "image/svg+xml", board.as_bytes())?,
            write_file(dir, output_dir, "painted", "painted.png", "image/png", &painted)?,
            keep_cut_out(&data_dir.join(&self.source_picture), dir, output_dir)?,
        ];

        let reprojection = if self.reproject {
            json!({"accepted": true})
        } else {
            json!({"accepted": false, "skipped": "turned_off"})
        };
        let mut metadata = Map::new();
        metadata.insert("seed".into(), json!(seed));
        metadata.insert("source_model".into(), json!(self.source_model));
        metadata.insert("source_picture".into(), json!(self.source_picture));
        metadata.insert("rasteriser".into(), json!(self.rasteriser));
        metadata.insert("materials".into(), json!(self.paints_materials()));
        metadata.insert("azimuth_degrees".into(), json!(round(rng.unit() * 40.0 - 20.0, 10.0)));
        metadata.insert("picture_iou".into(), json!(round(0.9 + rng.unit() * 0.08, 1000.0)));
        metadata.insert("coverage".into(), json!(round(0.93 + rng.unit() * 0.06, 1000.0)));
        metadata.insert("texture_size".into(), json!(TEXTURE_SIZE));
        metadata.insert("view_size".into(), json!(self.view_size.unwrap_or(self.sides()[0])));
        metadata.insert("face_count".into(), json!(mesh.indices.len() / 3));
        metadata.insert("reprojection".into(), reprojection);
        Ok(Output { artefacts, metadata })
    }
}

/// Round to a number of decimals given as a power of ten, so the metadata reads like the real
/// worker's (one decimal for an angle, three for a ratio).
fn round(value: f32, scale: f32) -> f64 {
    f64::from((value * scale).round() / scale)
}

pub fn schema() -> Value {
    json!({
        "type": "object",
        "required": ["source_model", "source_picture"],
        "additionalProperties": false,
        "properties": {
            "source_model": {
                "description": "Path of the GLB to paint again, relative to the data directory.",
                "type": "string",
                "minLength": 1
            },
            "source_picture": {
                "description": "Path of the picture the model was made from. An opaque one is cut out first.",
                "type": "string",
                "minLength": 1
            },
            "materials": {
                "description": "Paint the metalness and roughness as well (8 more steps).",
                "type": "boolean",
                "default": true
            },
            "reproject": {
                "description": "Then project the picture itself where it sees the surface squarely.",
                "type": "boolean",
                "default": true
            },
            "view_size": {
                "description": "Side of each of the six painted views, in pixels: larger views give a sharper texture and need more GPU memory. UltraTex paints at 1024, 1536 or 2048, MV-Adapter at 768 or 1024. Left out, the painter's usual size: the first of its list.",
                "type": "integer",
                "enum": [768, 1024, 1536, 2048]
            },
            "seed": {
                "description": "Same seed, same model, same picture: the same painting.",
                "type": "integer",
                "minimum": 0,
                "maximum": u32::MAX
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

/// A PNG of two columns and three rows of tiles, one hue each, standing for the six views.
///
/// The pixels are written in stored (uncompressed) deflate blocks: the file is small and this
/// avoids a compression dependency for a simulated picture.
fn painted_png(hue: f32) -> Vec<u8> {
    let (width, height) = (2 * TILE, 3 * TILE);
    let mut raw = Vec::with_capacity(height * (1 + 3 * width));
    for y in 0..height {
        raw.push(0); // filter: none
        for x in 0..width {
            let tile = (y / TILE) * 2 + x / TILE;
            let [r, g, b] = hsl_to_rgb(hue + 12.0 * tile as f32, 0.55, 0.5);
            raw.extend([r, g, b].map(|c| (c * 255.0).round() as u8));
        }
    }

    let mut zlib = vec![0x78, 0x01];
    let mut blocks = raw.chunks(65_535).peekable();
    while let Some(block) = blocks.next() {
        zlib.push(u8::from(blocks.peek().is_none()));
        zlib.extend((block.len() as u16).to_le_bytes());
        zlib.extend((!(block.len() as u16)).to_le_bytes());
        zlib.extend(block);
    }
    zlib.extend(adler32(&raw).to_be_bytes());

    let mut header = Vec::new();
    header.extend((width as u32).to_be_bytes());
    header.extend((height as u32).to_be_bytes());
    header.extend([8, 2, 0, 0, 0]); // 8 bits, RGB, default compression, filter and interlace
    let mut png = b"\x89PNG\r\n\x1a\n".to_vec();
    for (kind, data) in [(b"IHDR", header), (b"IDAT", zlib), (b"IEND", Vec::new())] {
        png.extend((data.len() as u32).to_be_bytes());
        let start = png.len();
        png.extend(kind);
        png.extend(&data);
        let crc = crc32(&png[start..]);
        png.extend(crc.to_be_bytes());
    }
    png
}

fn adler32(data: &[u8]) -> u32 {
    let (mut a, mut b) = (1u32, 0u32);
    for &byte in data {
        a = (a + u32::from(byte)) % 65_521;
        b = (b + a) % 65_521;
    }
    (b << 16) | a
}

fn crc32(data: &[u8]) -> u32 {
    let mut crc = u32::MAX;
    for &byte in data {
        crc ^= u32::from(byte);
        for _ in 0..8 {
            crc = if crc & 1 == 1 { (crc >> 1) ^ 0xedb8_8320 } else { crc >> 1 };
        }
    }
    !crc
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::files;

    /// A data directory with a model (the vase of `shape.generate`) and a picture.
    fn data_dir() -> tempfile::TempDir {
        let dir = tempfile::tempdir().unwrap();
        let mesh = super::super::shape::vase(3);
        std::fs::write(dir.path().join("model.glb"), glb::encode(&mesh, [0.5, 0.5, 0.5, 1.0]))
            .unwrap();
        std::fs::write(dir.path().join("picture.png"), b"x").unwrap();
        dir
    }

    fn request(extra: Value) -> Value {
        let mut value = json!({"source_model": "model.glb", "source_picture": "picture.png"});
        value.as_object_mut().unwrap().extend(extra.as_object().unwrap().clone());
        value
    }

    #[test]
    fn the_task_is_advertised_with_its_schema_and_its_model() {
        use crate::profile::{Profile, ProfileKind};
        let profile = Profile::new(ProfileKind::Shape);
        let task = profile.manifest.tasks.iter().find(|t| t.name == TASK).unwrap();
        assert_eq!(task.model.as_deref(), Some(MODEL));
        assert_eq!(task.params_schema["required"], json!(["source_model", "source_picture"]));
        let model = profile.model(Some(MODEL)).unwrap();
        assert_eq!(model.role.as_deref(), Some("repaint"));
        assert_eq!(model.download_mb, Some(12_124));
        assert_eq!(model.licence.commercial_use, glaise_protocol::worker::CommercialUse::Forbidden);
    }

    #[test]
    fn parse_refuses_a_missing_or_escaping_path() {
        let dir = data_dir();
        assert!(Params::parse(&request(json!({})), dir.path(), None).is_ok());
        for (name, path) in [
            ("source_model", "../model.glb"),
            ("source_picture", "/etc/passwd"),
            ("source_model", "missing.glb"),
            ("source_picture", "missing.png"),
        ] {
            let error =
                Params::parse(&request(json!({ name: path })), dir.path(), None).unwrap_err();
            assert!(error.contains(name), "{error}");
        }
        assert!(Params::parse(&json!({"source_model": "model.glb"}), dir.path(), None).is_err());
        assert!(Params::parse(&request(json!({"download": true})), dir.path(), None).is_err());
    }

    #[test]
    fn the_rasteriser_is_checked_and_reported() {
        let dir = data_dir();
        let output_dir = Path::new("jobs/r");
        std::fs::create_dir_all(dir.path().join(output_dir)).unwrap();
        assert_eq!(schema()["properties"]["rasteriser"]["default"], "glaise");
        for (asked, expected) in
            [(json!({}), "glaise"), (json!({"rasteriser": "nvdiffrast"}), "nvdiffrast")]
        {
            let params = Params::parse(&request(asked), dir.path(), None).unwrap();
            let written = params.write(dir.path(), &dir.path().join(output_dir), output_dir);
            assert_eq!(written.unwrap().metadata["rasteriser"], expected);
        }
        let refused = Params::parse(&request(json!({"rasteriser": "x"})), dir.path(), None);
        assert!(refused.unwrap_err().contains("`rasteriser`"));

        // As for an export: nvdiffrast is refused until it is downloaded, whatever the painter.
        files::set_complete(dir.path(), MODEL, true).unwrap();
        let asked = json!({"rasteriser": "nvdiffrast"});
        let params = Params::parse(&request(asked), dir.path(), None).unwrap();
        let refusal = params.refusal(dir.path()).expect("nvdiffrast is not downloaded");
        assert_eq!(refusal.code, ErrorCode::ModelMissing);
        assert!(refusal.message.contains("nvdiffrast"));
        files::set_complete(dir.path(), crate::tasks::shape::NVDIFFRAST, true).unwrap();
        assert!(params.refusal(dir.path()).is_none());
    }

    #[test]
    fn the_result_has_its_artefacts_the_cut_out_and_every_fact_of_the_contract() {
        let dir = data_dir();
        let output_dir = Path::new("jobs/r");
        let output = dir.path().join(output_dir);
        std::fs::create_dir_all(&output).unwrap();
        let params = Params::parse(&request(json!({"seed": 5})), dir.path(), None).unwrap();
        let written = params.write(dir.path(), &output, output_dir).unwrap();

        let roles: Vec<_> = written.artefacts.iter().map(|a| a.role.as_str()).collect();
        assert_eq!(roles, ["model", "views", "painted", "cut_out"]);
        for artefact in &written.artefacts {
            assert!(dir.path().join(&artefact.path).is_file(), "{}", artefact.path);
        }
        // The picture follows the model: a step after the repaint is given it, or finds it there.
        assert_eq!(written.artefacts[3].path, "jobs/r/cut_out.png");
        let png = std::fs::read(output.join("painted.png")).unwrap();
        assert_eq!(&png[..8], b"\x89PNG\r\n\x1a\n");
        assert_eq!(&png[16..24], [0, 0, 0, 128, 0, 0, 0, 192]);
        let (mesh, _) = rigged::read(&output.join("model.glb")).unwrap();
        assert_eq!(written.metadata["face_count"], mesh.indices.len() / 3);
        assert_eq!(written.metadata["reprojection"], json!({"accepted": true}));
        assert_eq!(written.metadata["seed"], 5);
        assert_eq!(written.metadata["materials"], true);
        for key in [
            "source_model",
            "source_picture",
            "azimuth_degrees",
            "picture_iou",
            "coverage",
            "texture_size",
            "view_size",
        ] {
            assert!(written.metadata.contains_key(key), "{key}");
        }
    }

    #[test]
    fn the_views_are_painted_at_a_side_the_painter_offers() {
        let dir = data_dir();
        let output_dir = Path::new("jobs/r");
        let output = dir.path().join(output_dir);
        std::fs::create_dir_all(&output).unwrap();
        for (model, asked, painted) in [
            (MODEL, json!({}), 1024),
            (MODEL, json!({"view_size": 2048}), 2048),
            (MV_ADAPTER, json!({}), 768),
            (MV_ADAPTER, json!({"view_size": 1024}), 1024),
            (MV_ADAPTER, json!({"view_size": null}), 768),
        ] {
            let params = Params::parse(&request(asked), dir.path(), Some(model)).unwrap();
            let metadata = params.write(dir.path(), &output, output_dir).unwrap().metadata;
            assert_eq!(metadata["view_size"], painted, "{model}");
        }
        for (model, asked) in [(MV_ADAPTER, 1536), (MODEL, 768), (MODEL, 900)] {
            let request = request(json!({"view_size": asked}));
            let error = Params::parse(&request, dir.path(), Some(model)).unwrap_err();
            assert!(error.contains("`view_size`"), "{error}");
        }
    }

    #[test]
    fn the_materials_add_steps_and_reproject_off_is_reported() {
        let dir = data_dir();
        let with = Params::parse(&request(json!({})), dir.path(), None).unwrap();
        let without =
            Params::parse(&request(json!({"materials": false})), dir.path(), None).unwrap();
        assert_eq!(with.stages()[1].steps, without.stages()[1].steps + 8);

        let output_dir = Path::new("jobs/r");
        let output = dir.path().join(output_dir);
        std::fs::create_dir_all(&output).unwrap();
        let params =
            Params::parse(&request(json!({"reproject": false})), dir.path(), None).unwrap();
        let metadata = params.write(dir.path(), &output, output_dir).unwrap().metadata;
        assert_eq!(metadata["reprojection"], json!({"accepted": false, "skipped": "turned_off"}));
    }

    #[test]
    fn mv_adapter_paints_only_colours_and_checks_its_own_files() {
        let dir = data_dir();
        let output_dir = Path::new("jobs/r");
        let output = dir.path().join(output_dir);
        std::fs::create_dir_all(&output).unwrap();
        for materials in [true, false] {
            let params = Params::parse(
                &request(json!({"model": MV_ADAPTER, "materials": materials})),
                dir.path(),
                None,
            )
            .unwrap();
            assert!(params.refusal(dir.path()).is_none());
            assert_eq!(params.stages()[1].steps, COLOUR_STEPS);
            let result = params.write(dir.path(), &output, output_dir).unwrap();
            assert_eq!(result.metadata["materials"], false);
        }

        assert!(!files::complete(dir.path(), MODEL));
        files::set_complete(dir.path(), MV_ADAPTER, false).unwrap();
        let params = Params::parse(&request(json!({})), dir.path(), Some(MV_ADAPTER)).unwrap();
        let refusal = params.refusal(dir.path()).expect("MV-Adapter was deleted");
        assert_eq!(refusal.code, ErrorCode::ModelMissing);
        assert_eq!(refusal.message, "Download MV-Adapter in the Models window.");
    }

    #[test]
    fn the_job_fails_with_model_missing_until_the_model_is_fetched() {
        let dir = data_dir();
        let params = Params::parse(&request(json!({})), dir.path(), None).unwrap();
        let refusal = params.refusal(dir.path()).expect("the model is not on the machine");
        assert_eq!(refusal.code, ErrorCode::ModelMissing);
        assert!(refusal.message.contains("Models window"));
        files::set_complete(dir.path(), MODEL, true).unwrap();
        assert!(params.refusal(dir.path()).is_none());
    }
}
