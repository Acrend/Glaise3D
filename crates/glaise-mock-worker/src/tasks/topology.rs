//! The head topology study, an experimental and opt-in feature: three jobs.
//!
//! - `shape.topology_prepare` cuts the head of a textured model and renders what the image model
//!   draws over: the head from views 6 to 14 and its textured front;
//! - `image.topology` draws over those renders: nine cages, three contours and one front;
//! - `shape.topology_build` places a ring window round each feature of the face, reads the
//!   drawings and builds an editable all-quad mesh of the head, which it audits.
//!
//! The jobs pass each other a bundle, `topology.json`, as the jobs of the redrawn head do
//! (ADR 0055). Building again with other `rings` on the same bundle applies a correction without
//! drawing again. The real workers cut, draw and rebuild; these write the same files with simple
//! content. The mesh is a quad sphere open at the neck, with closed loops round the places of the
//! features, and its report is true of that mesh: its counts and checks are computed from it.

use std::collections::HashMap;
use std::io;
use std::path::Path;

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};

use super::head::{self, existing};
use super::rig::write_file;
use super::{Output, SimulatedFailure, Stage, default_seed, image};
use crate::{png, rigged};

pub const PREPARE_TASK: &str = "shape.topology_prepare";
pub const IMAGE_TASK: &str = "image.topology";
pub const BUILD_TASK: &str = "shape.topology_build";
/// The cut and the renders are made by the code of the head, declared as a model so that their
/// memory is planned. The build runs on the CPU and needs no model.
pub const PREPARE_MODEL: &str = head::MODEL;

pub const FORMAT: &str = "glaise3d.topology/1";
pub const REPORT_FORMAT: &str = "glaise3d.topology-report/1";
const BUNDLE_FILE: &str = "topology.json";
/// The side of the views the rings are placed on, in pixels.
const VIEW_SIDE: f64 = 1024.0;
const CAGE_VIEWS: [u32; 9] = [6, 7, 8, 9, 10, 11, 12, 13, 14];
const CONTOUR_VIEWS: [u32; 3] = [6, 9, 10];
const FRONT_VIEW: u32 = 6;
/// The side the cages and the contours are drawn at; the front is drawn at the side of a view.
const DRAWN_SIDE: u32 = 768;
/// The share of the model's height that the simulated head takes, as a radius.
const HEAD_SHARE: f64 = 0.12;
/// Cells along each side of each face of the cube the simulated head is rounded from.
const CELLS: usize = 12;
/// The side of the pictures of the windows, in pixels: a quarter of a view.
const WINDOWS_SIDE: usize = 256;

pub const RING_NAMES: [&str; 7] =
    ["left eye", "right eye", "left nostril", "right nostril", "mouth", "left ear", "right ear"];
const DRAWINGS: [&str; 3] = ["cage", "contour", "front"];

/// One ring window, as the interface sends it back to `shape.topology_build` and as the report
/// lists it (without its confidence and its loops). In pixels of the 1024 px views.
#[derive(Debug, Clone, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Ring {
    name: String,
    view: u32,
    drawing: String,
    centre: [f64; 2],
    axes: [f64; 2],
    /// Degrees.
    tilt: f64,
    grid: [u32; 2],
    scales: Vec<f64>,
    #[serde(default)]
    disabled: bool,
}

/// The windows the simulated build proposes, with its confidence in each. Their places are those
/// the lab found on a real head; the mouth is left out, as it often is when no contour is clear.
fn proposal() -> Vec<(Ring, f64)> {
    let ring = |name: &str, view, drawing: &str, centre, axes, tilt, grid, scales: &[f64]| Ring {
        name: name.into(),
        view,
        drawing: drawing.into(),
        centre,
        axes,
        tilt,
        grid,
        scales: scales.to_vec(),
        disabled: name == "mouth",
    };
    let eye = [0.66, 0.84, 1.0, 1.21, 1.45];
    let nostril = [0.55, 0.8, 1.0, 1.32];
    let ear = [0.45, 0.62, 0.77, 0.9, 1.0, 1.14];
    vec![
        (ring("left eye", 6, "contour", [419.0, 458.0], [46.0, 20.0], -4.0, [8, 4], &eye), 0.72),
        (ring("right eye", 6, "contour", [609.0, 465.0], [46.0, 20.0], 6.0, [8, 4], &eye), 0.69),
        (
            ring("left nostril", 6, "contour", [474.0, 550.0], [16.0, 7.0], 29.0, [4, 2], &nostril),
            0.53,
        ),
        (
            ring(
                "right nostril",
                6,
                "contour",
                [551.0, 550.0],
                [16.0, 7.0],
                -27.0,
                [4, 2],
                &nostril,
            ),
            0.55,
        ),
        (
            ring(
                "mouth",
                6,
                "front",
                [486.0, 637.0],
                [73.0, 18.0],
                1.0,
                [10, 4],
                &[0.55, 0.78, 1.0, 1.22],
            ),
            0.37,
        ),
        (ring("left ear", 9, "contour", [477.0, 513.0], [44.0, 76.0], -16.0, [6, 8], &ear), 0.58),
        (ring("right ear", 10, "contour", [545.0, 507.0], [44.0, 76.0], 16.0, [6, 8], &ear), 0.65),
    ]
}

const PROPOSAL_WARNING: &str = "mouth: no clear contour was drawn, its ring was left out";

/// Parameters of `shape.topology_prepare`.
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PrepareParams {
    /// Path of the GLB to study, relative to the data directory.
    model: String,
    pub simulate_failure: Option<SimulatedFailure>,
}

/// Parameters of `image.topology`. The image model is chosen as for any picture.
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ImageParams {
    /// Path of the `topology.json` of the preparation, relative to the data directory.
    topology: String,
    seed: Option<u32>,
    pub simulate_failure: Option<SimulatedFailure>,
}

/// Parameters of `shape.topology_build`.
#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BuildParams {
    /// Path of the `topology.json` of the drawings, relative to the data directory.
    topology: String,
    /// Replaces the proposed windows: how a correction is applied without the GPU.
    rings: Option<Vec<Ring>>,
    pub simulate_failure: Option<SimulatedFailure>,
}

fn invalid(message: String) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}

/// The bundle at `path`, checked: its format, and the files it names inside the data directory.
fn read_bundle(data_dir: &Path, path: &str) -> io::Result<Map<String, Value>> {
    let text = std::fs::read_to_string(data_dir.join(path))?;
    let Ok(Value::Object(bundle)) = serde_json::from_str::<Value>(&text) else {
        return Err(invalid(format!("`topology`: `{path}` is not a JSON object")));
    };
    if bundle.get("format") != Some(&json!(FORMAT)) {
        return Err(invalid(format!("`topology`: `{path}` is not a {FORMAT} bundle")));
    }
    for key in ["model", "settings", "data", "face"] {
        let file = bundle.get(key).and_then(Value::as_str).unwrap_or_default();
        existing(data_dir, key, file).map_err(invalid)?;
    }
    Ok(bundle)
}

impl PrepareParams {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        existing(data_dir, "model", &params.model)?;
        Ok(params)
    }

    pub fn write(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let (mesh, _) = rigged::read(&data_dir.join(&self.model))?;
        let (low, high) = bounds(mesh.positions.iter().map(|p| p.map(f64::from)));
        let height = (high[1] - low[1]).max(1e-6);
        let radius = HEAD_SHARE * height;
        let centre = [(low[0] + high[0]) / 2.0, high[1] - radius, (low[2] + high[2]) / 2.0];
        let settings = json!({
            "size": VIEW_SIDE,
            "views": CAGE_VIEWS,
            "cage_views": CAGE_VIEWS,
            "contour_views": CONTOUR_VIEWS,
            "front_view": FRONT_VIEW,
            "head": {"centre": centre, "radius": radius, "height": height},
        });
        let settings = write_file(
            dir,
            output_dir,
            "topology_settings",
            "settings.json",
            "application/json",
            &{ serde_json::to_vec(&settings)? },
        )?;
        // An empty NumPy archive (an empty zip): the real one holds the depth and the atlas.
        let mut npz = b"PK\x05\x06".to_vec();
        npz.extend([0; 18]);
        let data =
            write_file(dir, output_dir, "topology_data", "topology.npz", "application/zip", &npz)?;
        let seed = u64::from(default_seed(&self.model));
        let face = image::render("Head, textured front", 1024, 1024, seed);
        let face = write_file(dir, output_dir, "topology_face", "face.svg", "image/svg+xml", {
            face.as_bytes()
        })?;

        let mut renders = Vec::new();
        for view in CAGE_VIEWS {
            let drawing = image::render(
                &format!("Head, view {view}"),
                DRAWN_SIDE,
                DRAWN_SIDE,
                seed + u64::from(view),
            );
            let name = format!("render_{view}.svg");
            renders.push(write_file(
                dir,
                output_dir,
                "topology_render",
                &name,
                "image/svg+xml",
                drawing.as_bytes(),
            )?);
        }
        let render =
            |view: u32| renders[CAGE_VIEWS.iter().position(|&v| v == view).unwrap()].path.clone();
        let mut requests: Vec<Value> = CAGE_VIEWS
            .iter()
            .map(|&view| json!({"role": "cage", "view": view, "render": render(view), "size": DRAWN_SIDE}))
            .collect();
        requests.extend(CONTOUR_VIEWS.iter().map(
            |&view| json!({"role": "contour", "view": view, "render": render(view), "size": DRAWN_SIDE}),
        ));
        requests.push(json!({"role": "front", "view": FRONT_VIEW, "render": render(FRONT_VIEW), "size": 1024}));
        let request_count = requests.len();
        let bundle = json!({
            "format": FORMAT,
            "model": self.model,
            "settings": settings.path,
            "data": data.path,
            "face": face.path,
            "requests": requests,
        });
        let bundle = write_file(dir, output_dir, "topology", BUNDLE_FILE, "application/json", &{
            serde_json::to_vec(&bundle)?
        })?;

        let mut metadata = Map::new();
        metadata.insert("source_model".into(), json!(self.model));
        metadata.insert("views".into(), json!(CAGE_VIEWS.len()));
        metadata.insert("requests".into(), json!(request_count));
        metadata.insert("face_count".into(), json!(mesh.indices.len() / 3));
        let mut artefacts = vec![bundle, settings, data, face];
        artefacts.extend(renders);
        Ok(Output { artefacts, metadata })
    }
}

impl ImageParams {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        existing(data_dir, "topology", &params.topology)?;
        Ok(params)
    }

    /// Every request drawn, saved at 1024 px, and the bundle passed on with its `drawings`.
    pub fn write(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let mut bundle = read_bundle(data_dir, &self.topology)?;
        let seed = self.seed.unwrap_or_else(|| default_seed(&self.topology));
        let requests =
            bundle.get("requests").and_then(Value::as_array).cloned().unwrap_or_default();
        if requests.is_empty() {
            return Err(invalid("`topology`: the bundle asks for no drawing".into()));
        }
        let mut drawings = Vec::new();
        let mut artefacts = Vec::new();
        for (index, request) in requests.iter().enumerate() {
            let role = request["role"].as_str().unwrap_or_default();
            let view = request["view"].as_u64().unwrap_or_default();
            let render = request["render"].as_str().unwrap_or_default();
            existing(data_dir, "render", render).map_err(invalid)?;
            let picture = image::render(
                &format!("{role} drawing, view {view}"),
                1024,
                1024,
                u64::from(seed) + index as u64,
            );
            let name = format!("drawing_{role}_{view}.svg");
            let artefact = write_file(
                dir,
                output_dir,
                "topology_drawing",
                &name,
                "image/svg+xml",
                picture.as_bytes(),
            )?;
            drawings.push(json!({"role": role, "view": view, "picture": artefact.path}));
            artefacts.push(artefact);
        }
        bundle.insert("drawings".into(), json!(drawings));
        let bundle = write_file(dir, output_dir, "topology", BUNDLE_FILE, "application/json", &{
            serde_json::to_vec(&bundle)?
        })?;
        artefacts.insert(0, bundle);
        let mut metadata = Map::new();
        metadata.insert("seed".into(), json!(seed));
        metadata.insert("drawings".into(), json!(drawings.len()));
        metadata.insert("steps".into(), json!(4));
        metadata.insert("guidance".into(), json!(1.0));
        Ok(Output { artefacts, metadata })
    }
}

impl BuildParams {
    pub fn parse(value: &Value, data_dir: &Path) -> Result<Self, String> {
        let params: Self = serde_json::from_value(value.clone()).map_err(|e| e.to_string())?;
        existing(data_dir, "topology", &params.topology)?;
        for (index, ring) in params.rings.iter().flatten().enumerate() {
            let at = format!("`rings[{index}]`");
            if !RING_NAMES.contains(&ring.name.as_str()) {
                return Err(format!("{at}: unknown feature `{}`", ring.name));
            }
            if params.rings.iter().flatten().filter(|other| other.name == ring.name).count() > 1 {
                return Err(format!("{at}: `{}` is given twice", ring.name));
            }
            if !CAGE_VIEWS.contains(&ring.view) {
                return Err(format!("{at}: `view` must be one of {CAGE_VIEWS:?}"));
            }
            if !DRAWINGS.contains(&ring.drawing.as_str()) {
                return Err(format!("{at}: `drawing` must be one of {DRAWINGS:?}"));
            }
            let positive = |x: f64| x.is_finite() && x > 0.0;
            if !ring.axes.iter().all(|&x| positive(x))
                || ring.scales.is_empty()
                || !ring.scales.iter().all(|&x| positive(x))
                || ring.grid.contains(&0)
                || !ring.centre.iter().chain([&ring.tilt]).all(|x| x.is_finite())
            {
                return Err(format!("{at}: axes, scales and grid must be above 0"));
            }
        }
        Ok(params)
    }

    /// Why the windows give no mesh, in a sentence that names the stage and the view: here, a
    /// window that reaches out of the picture of its view. As the real worker, the build then
    /// hands back its report with this reason and the windows, so that they can be corrected.
    fn refusal(&self) -> Option<String> {
        let ring = self.rings.iter().flatten().filter(|ring| !ring.disabled).find(|ring| {
            let reach =
                ring.axes[0].max(ring.axes[1]) * ring.scales.iter().copied().fold(0.0, f64::max);
            ring.centre.iter().any(|&c| c - reach < 0.0 || c + reach > VIEW_SIDE)
        })?;
        Some(format!(
            "rings, view {}: the window of the {} leaves the model: move or shrink it",
            ring.view, ring.name
        ))
    }

    pub fn write(&self, data_dir: &Path, dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let bundle = read_bundle(data_dir, &self.topology)?;
        if !bundle.get("drawings").is_some_and(Value::is_array) {
            return Err(invalid("`topology`: the head was not drawn yet (no `drawings`)".into()));
        }
        let settings: Value = serde_json::from_slice(&std::fs::read(
            data_dir.join(bundle["settings"].as_str().unwrap_or_default()),
        )?)?;
        let head = &settings["head"];
        let number = |value: &Value| value.as_f64().unwrap_or(1.0);
        let centre = [0, 1, 2].map(|axis| head["centre"][axis].as_f64().unwrap_or(0.0));
        let (radius, height) = (number(&head["radius"]), number(&head["height"]));

        let proposed = proposal();
        let confidence = |name: &str| {
            proposed.iter().find(|(ring, _)| ring.name == name).map_or(0.0, |(_, c)| *c)
        };
        let (rings, mut warnings) = match &self.rings {
            Some(rings) => {
                let warnings = rings
                    .iter()
                    .filter(|ring| ring.disabled)
                    .map(|ring| {
                        format!(
                            "{}: its ring was switched off, no loop was made round it",
                            ring.name
                        )
                    })
                    .collect();
                (rings.clone(), warnings)
            }
            None => (
                proposed.iter().map(|(ring, _)| ring.clone()).collect(),
                vec![PROPOSAL_WARNING.to_string()],
            ),
        };

        let refusal = self.refusal();
        let made = refusal.is_none();
        let mesh = QuadHead::new(CELLS, centre, radius);
        let mut loops = Vec::new();
        let mut listed = Vec::new();
        for ring in &rings {
            let found =
                if ring.disabled || !made { Vec::new() } else { mesh.feature_loops(&ring.name) };
            let mut entry = serde_json::to_value(ring)?;
            entry["confidence"] = json!(confidence(&ring.name));
            entry["loops"] = json!(found.len());
            listed.push(entry);
            loops.extend(found);
        }
        let audit = mesh.audit(height);
        if !audit.valid {
            // As the real worker: a mesh that fails the audit is not a result.
            return Err(invalid("Auditing: the mesh is not a single all-quad surface".into()));
        }
        if rings.iter().all(|ring| ring.disabled) {
            warnings.push("every ring is switched off: the mesh follows the cages alone".into());
        }
        let report = json!({
            "format": REPORT_FORMAT,
            "model": bundle["model"],
            "refusal": refusal,
            "quads": if made { mesh.quads.len() } else { 0 },
            "vertices": if made { mesh.positions.len() } else { 0 },
            "valid": made,
            "checks": made.then(|| json!({
                "all_quads": audit.all_quads,
                "one_rim": audit.one_rim,
                "connected": audit.connected,
                "manifold": audit.manifold,
                "crossings": 0,
                "folded": audit.folded,
            })),
            "irregular_vertices": made.then_some(audit.irregular),
            "distance_p95": made.then_some(audit.distance_p95),
            "rings": listed,
            "loops": loops,
            "warnings": warnings,
        });

        let mut artefacts = Vec::new();
        if made {
            artefacts.push(write_file(
                dir,
                output_dir,
                "topology_mesh",
                "head_quads.obj",
                "model/obj",
                mesh.obj().as_bytes(),
            )?);
        }
        artefacts.push(write_file(
            dir,
            output_dir,
            "topology_report",
            "topology_report.json",
            "application/json",
            &{ serde_json::to_vec_pretty(&report)? },
        )?);
        for view in CONTOUR_VIEWS {
            let picture = windows_png(view, &rings);
            let name = format!("windows_{view}.png");
            artefacts.push(write_file(
                dir,
                output_dir,
                "topology_windows",
                &name,
                "image/png",
                &picture,
            )?);
        }
        let mut metadata = Map::new();
        metadata.insert("quads".into(), report["quads"].clone());
        metadata.insert("vertices".into(), report["vertices"].clone());
        metadata.insert("loops".into(), json!(report["loops"].as_array().map_or(0, Vec::len)));
        metadata.insert("valid".into(), json!(made));
        metadata.insert("refusal".into(), report["refusal"].clone());
        metadata.insert("distance_p95".into(), report["distance_p95"].clone());
        Ok(Output { artefacts, metadata })
    }
}

fn bounds(points: impl Iterator<Item = [f64; 3]>) -> ([f64; 3], [f64; 3]) {
    points.fold(([f64::MAX; 3], [f64::MIN; 3]), |(low, high), p| {
        ([0, 1, 2].map(|i| low[i].min(p[i])), [0, 1, 2].map(|i| high[i].max(p[i])))
    })
}

/// A face of the cube the head is rounded from. The neck is where the bottom face would be.
#[derive(Debug, Clone, Copy)]
enum Side {
    Front,
    Back,
    Right,
    Left,
    Top,
}

/// An all-quad sphere open at the bottom, rounded from the five faces of a cube of `cells`
/// cells a side: one rim at the neck, and quads that wind outwards.
struct QuadHead {
    cells: usize,
    positions: Vec<[f64; 3]>,
    quads: Vec<[u32; 4]>,
    index: HashMap<[usize; 3], u32>,
    centre: [f64; 3],
    radius: f64,
}

impl QuadHead {
    fn new(cells: usize, centre: [f64; 3], radius: f64) -> Self {
        let mut head = Self {
            cells,
            positions: Vec::new(),
            quads: Vec::new(),
            index: HashMap::new(),
            centre,
            radius,
        };
        for side in [Side::Front, Side::Back, Side::Right, Side::Left, Side::Top] {
            for a in 0..cells {
                for b in 0..cells {
                    let quad = [(a, b), (a + 1, b), (a + 1, b + 1), (a, b + 1)]
                        .map(|(a, b)| head.vertex(side, a, b));
                    head.quads.push(quad);
                }
            }
        }
        head
    }

    /// The point of the cube at (`a`, `b`) on `side`, with `a` and `b` chosen so that the quads
    /// wind outwards. On the front, `a` goes to the left of the front picture's right.
    fn lattice(&self, side: Side, a: usize, b: usize) -> [usize; 3] {
        let n = self.cells;
        match side {
            Side::Front => [a, b, n],
            Side::Back => [n - a, b, 0],
            Side::Right => [n, b, n - a],
            Side::Left => [0, b, a],
            Side::Top => [a, n, n - b],
        }
    }

    fn vertex(&mut self, side: Side, a: usize, b: usize) -> u32 {
        let key = self.lattice(side, a, b);
        if let Some(&index) = self.index.get(&key) {
            return index;
        }
        let cube = key.map(|l| 2.0 * l as f64 / self.cells as f64 - 1.0);
        let length = cube.iter().map(|x| x * x).sum::<f64>().sqrt();
        let point = [0, 1, 2].map(|i| self.centre[i] + self.radius * cube[i] / length);
        let index = self.positions.len() as u32;
        self.positions.push(point);
        self.index.insert(key, index);
        index
    }

    /// The closed edge path round (`a`, `b`) on `side` at `distance` cells: a square of the grid.
    fn ring(&self, side: Side, (a, b): (usize, usize), distance: usize) -> Vec<u32> {
        let (low_a, high_a, low_b, high_b) =
            (a - distance, a + distance, b - distance, b + distance);
        let mut corners = Vec::new();
        corners.extend((low_a..high_a).map(|a| (a, low_b)));
        corners.extend((low_b..high_b).map(|b| (high_a, b)));
        corners.extend((low_a + 1..=high_a).rev().map(|a| (a, high_b)));
        corners.extend((low_b + 1..=high_b).rev().map(|b| (low_a, b)));
        corners.into_iter().map(|(a, b)| self.index[&self.lattice(side, a, b)]).collect()
    }

    /// The loops round a feature of the face, innermost first. The places suit 12 cells a side.
    fn feature_loops(&self, name: &str) -> Vec<Vec<u32>> {
        let (side, at, distances): (Side, (usize, usize), &[usize]) = match name {
            "left eye" => (Side::Front, (3, 9), &[1, 2]),
            "right eye" => (Side::Front, (9, 9), &[1, 2]),
            "left nostril" => (Side::Front, (4, 5), &[1]),
            "right nostril" => (Side::Front, (8, 5), &[1]),
            "mouth" => (Side::Front, (6, 2), &[1]),
            "left ear" => (Side::Left, (6, 7), &[1, 2]),
            "right ear" => (Side::Right, (6, 7), &[1, 2]),
            _ => return Vec::new(),
        };
        distances.iter().map(|&distance| self.ring(side, at, distance)).collect()
    }

    /// The geometry checks of the report, computed on the mesh itself.
    fn audit(&self, height: f64) -> Audit {
        let all_quads =
            self.quads.iter().all(|quad| (0..4).all(|i| (i + 1..4).all(|j| quad[i] != quad[j])));
        let mut edges: HashMap<(u32, u32), usize> = HashMap::new();
        let mut directed: HashMap<(u32, u32), usize> = HashMap::new();
        for quad in &self.quads {
            for i in 0..4 {
                let (a, b) = (quad[i], quad[(i + 1) % 4]);
                *edges.entry((a.min(b), a.max(b))).or_default() += 1;
                *directed.entry((a, b)).or_default() += 1;
            }
        }
        // Every edge between one or two quads, each way at most once: a manifold, oriented.
        let manifold = edges.values().all(|&n| n <= 2) && directed.values().all(|&n| n == 1);
        let rim: Vec<_> = edges.iter().filter(|&(_, &n)| n == 1).map(|(&edge, _)| edge).collect();
        let mut on_rim: HashMap<u32, usize> = HashMap::new();
        for &(a, b) in &rim {
            *on_rim.entry(a).or_default() += 1;
            *on_rim.entry(b).or_default() += 1;
        }
        let mut rims = Sets::new(self.positions.len());
        for &(a, b) in &rim {
            rims.join(a, b);
        }
        let rim_groups: std::collections::HashSet<_> =
            on_rim.keys().map(|&v| rims.find(v)).collect();
        let one_rim = rim_groups.len() == 1 && on_rim.values().all(|&n| n == 2);
        let mut parts = Sets::new(self.positions.len());
        for quad in &self.quads {
            for i in 1..4 {
                parts.join(quad[0], quad[i]);
            }
        }
        let first = parts.find(0);
        let connected = (0..self.positions.len() as u32).all(|v| parts.find(v) == first);

        let mut valence = vec![0usize; self.positions.len()];
        for &(a, b) in edges.keys() {
            valence[a as usize] += 1;
            valence[b as usize] += 1;
        }
        let irregular = (0..self.positions.len())
            .filter(|v| !on_rim.contains_key(&(*v as u32)) && valence[*v] != 4)
            .count();

        // A quad is folded when it faces the inside of the head. The distance is that of the
        // centre of each quad to the round surface it stands for, in thousandths of the height.
        let mut folded = 0;
        let mut distances = Vec::new();
        for quad in &self.quads {
            let p = quad.map(|v| self.positions[v as usize]);
            let mid = [0, 1, 2].map(|i| p.iter().map(|q| q[i]).sum::<f64>() / 4.0);
            let normal = cross(sub(p[2], p[0]), sub(p[3], p[1]));
            if dot(normal, sub(mid, self.centre)) <= 0.0 {
                folded += 1;
            }
            let gap = self.radius - dot(sub(mid, self.centre), sub(mid, self.centre)).sqrt();
            distances.push(gap.abs() / height * 1000.0);
        }
        distances.sort_by(f64::total_cmp);
        let p95 = distances[(distances.len() * 95 / 100).min(distances.len() - 1)];
        let distance_p95 = (p95 * 1000.0).round() / 1000.0;
        let valid = all_quads && manifold && one_rim && connected && folded == 0;
        Audit { all_quads, one_rim, connected, manifold, folded, irregular, distance_p95, valid }
    }

    /// The mesh as an OBJ file: `v` and `f` lines only, faces numbered from 1.
    fn obj(&self) -> String {
        let mut text = String::from("# Glaise3D head topology study (simulated)\n");
        for p in &self.positions {
            text.push_str(&format!("v {:.6} {:.6} {:.6}\n", p[0], p[1], p[2]));
        }
        for q in &self.quads {
            text.push_str(&format!("f {} {} {} {}\n", q[0] + 1, q[1] + 1, q[2] + 1, q[3] + 1));
        }
        text
    }
}

struct Audit {
    all_quads: bool,
    one_rim: bool,
    connected: bool,
    manifold: bool,
    folded: usize,
    irregular: usize,
    distance_p95: f64,
    valid: bool,
}

/// Disjoint sets of vertices, to count the pieces of a mesh and of its rim.
struct Sets(Vec<u32>);

impl Sets {
    fn new(count: usize) -> Self {
        Self((0..count as u32).collect())
    }

    fn find(&mut self, v: u32) -> u32 {
        let mut root = v;
        while self.0[root as usize] != root {
            root = self.0[root as usize];
        }
        self.0[v as usize] = root;
        root
    }

    fn join(&mut self, a: u32, b: u32) {
        let (a, b) = (self.find(a), self.find(b));
        self.0[a as usize] = b;
    }
}

fn sub(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

fn cross(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}

/// The contour drawing of `view` with its ring windows: one ellipse per scale, orange for a ring
/// that is used, grey for one switched off. A quarter of the size of the view.
fn windows_png(view: u32, rings: &[Ring]) -> Vec<u8> {
    const PAPER: [u8; 3] = [246, 243, 236];
    const INK: [u8; 3] = [70, 66, 62];
    const USED: [u8; 3] = [232, 106, 36];
    const OFF: [u8; 3] = [150, 150, 150];
    let scale = WINDOWS_SIDE as f64 / VIEW_SIDE;
    // The outline of the head as the contour drawing shows it: wider from the front.
    let outline = if view == FRONT_VIEW { [300.0, 390.0] } else { [340.0, 380.0] };
    let mut shapes = vec![([512.0, 520.0], outline, 0.0, INK)];
    for ring in rings.iter().filter(|ring| ring.view == view) {
        let colour = if ring.disabled { OFF } else { USED };
        for s in &ring.scales {
            shapes.push((ring.centre, [ring.axes[0] * s, ring.axes[1] * s], ring.tilt, colour));
        }
    }
    let mut pixels = vec![PAPER; WINDOWS_SIDE * WINDOWS_SIDE];
    for (index, pixel) in pixels.iter_mut().enumerate() {
        let x = ((index % WINDOWS_SIDE) as f64 + 0.5) / scale;
        let y = ((index / WINDOWS_SIDE) as f64 + 0.5) / scale;
        for &(centre, axes, tilt, colour) in &shapes {
            let (sin, cos) = tilt.to_radians().sin_cos();
            let (dx, dy) = (x - centre[0], y - centre[1]);
            let (u, v) = ((dx * cos + dy * sin) / axes[0], (-dx * sin + dy * cos) / axes[1]);
            let off_line = ((u * u + v * v).sqrt() - 1.0).abs() * axes[0].min(axes[1]) * scale;
            if off_line < 0.7 {
                *pixel = colour;
            }
        }
    }
    png::encode_rgb(WINDOWS_SIDE, WINDOWS_SIDE, &pixels)
}

pub fn prepare_stages() -> Vec<Stage> {
    vec![
        Stage { name: "cutting", label: "Cutting the head", steps: 0, millis: 800 },
        Stage { name: "rendering", label: "Rendering the views", steps: 9, millis: 1800 },
        Stage { name: "writing", label: "Writing the depth and the front", steps: 0, millis: 400 },
    ]
}

pub fn image_stages() -> Vec<Stage> {
    vec![Stage { name: "drawing", label: "Drawing over the renders", steps: 13, millis: 5200 }]
}

pub fn build_stages() -> Vec<Stage> {
    vec![
        Stage { name: "rings", label: "Placing the rings", steps: 0, millis: 500 },
        Stage { name: "reading", label: "Reading the drawings", steps: 0, millis: 600 },
        Stage { name: "quads", label: "Making quads", steps: 0, millis: 900 },
        Stage { name: "fitting", label: "Fitting to the model", steps: 0, millis: 600 },
        Stage { name: "auditing", label: "Auditing the mesh", steps: 0, millis: 400 },
    ]
}

fn failure() -> Value {
    json!({
        "description": "Mock worker only: make the job fail halfway with this error code.",
        "type": "string",
        "enum": ["out_of_memory", "internal"]
    })
}

fn bundle_param() -> Value {
    json!({
        "description": "Path of the `topology.json` bundle of the job before, relative to the data directory.",
        "type": "string",
        "minLength": 1
    })
}

pub fn prepare_schema() -> Value {
    json!({
        "type": "object",
        "required": ["model"],
        "additionalProperties": false,
        "properties": {
            "model": {
                "description": "Path of the textured model to study (a GLB artefact), relative to the data directory. It is never changed.",
                "type": "string",
                "minLength": 1
            },
            "simulate_failure": failure()
        }
    })
}

pub fn image_schema() -> Value {
    json!({
        "type": "object",
        "required": ["topology"],
        "additionalProperties": false,
        "properties": {
            "topology": bundle_param(),
            "seed": {"type": "integer", "minimum": 0, "maximum": u32::MAX, "default": 0},
            "simulate_failure": failure()
        }
    })
}

pub fn build_schema() -> Value {
    json!({
        "type": "object",
        "required": ["topology"],
        "additionalProperties": false,
        "properties": {
            "topology": bundle_param(),
            "rings": {
                "description": "Replaces the proposed ring windows, in pixels of the 1024 px views. A ring `disabled` gets no loop.",
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name", "view", "drawing", "centre", "axes", "tilt", "grid", "scales"],
                    "additionalProperties": false,
                    "properties": {
                        "name": {"type": "string", "enum": RING_NAMES},
                        "view": {"type": "integer", "minimum": 6, "maximum": 14},
                        "drawing": {"type": "string", "enum": DRAWINGS},
                        "centre": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                        "axes": {"type": "array", "items": {"type": "number", "exclusiveMinimum": 0}, "minItems": 2, "maxItems": 2},
                        "tilt": {"type": "number"},
                        "grid": {"type": "array", "items": {"type": "integer", "minimum": 1}, "minItems": 2, "maxItems": 2},
                        "scales": {"type": "array", "items": {"type": "number", "exclusiveMinimum": 0}, "minItems": 1},
                        "disabled": {"type": "boolean", "default": false}
                    }
                }
            },
            "simulate_failure": failure()
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::glb;
    use crate::tasks::TaskParams;

    fn data_dir() -> tempfile::TempDir {
        let dir = tempfile::tempdir().unwrap();
        let mesh = super::super::shape::vase(3);
        std::fs::write(dir.path().join("model.glb"), glb::encode(&mesh, [0.5, 0.5, 0.5, 1.0]))
            .unwrap();
        dir
    }

    fn run(dir: &Path, task: &str, params: Value, output: &str) -> Output {
        let params = TaskParams::parse(task, &params, dir, None).unwrap();
        params.write_outputs(dir, Path::new(output)).unwrap()
    }

    fn json_of(dir: &Path, path: &str) -> Value {
        serde_json::from_slice(&std::fs::read(dir.join(path)).unwrap()).unwrap()
    }

    /// The three jobs, as a chain runs them. Returns the bundle with the drawings.
    fn drawn(dir: &Path) -> String {
        let prepared = run(dir, PREPARE_TASK, json!({"model": "model.glb"}), "jobs/prep");
        let drawn =
            run(dir, IMAGE_TASK, json!({"topology": prepared.artefacts[0].path}), "jobs/img");
        drawn.artefacts[0].path.clone()
    }

    /// The faces of an OBJ, numbered from 0, and its number of vertices.
    fn read_obj(text: &str) -> (usize, Vec<Vec<u32>>) {
        let vertices = text.lines().filter(|line| line.starts_with("v ")).count();
        let faces = text
            .lines()
            .filter_map(|line| line.strip_prefix("f "))
            .map(|line| line.split_whitespace().map(|i| i.parse::<u32>().unwrap() - 1).collect())
            .collect();
        (vertices, faces)
    }

    #[test]
    fn the_three_jobs_pass_the_bundle_on_and_end_with_a_quad_mesh_and_its_report() {
        let dir = data_dir();
        let prepared = run(dir.path(), PREPARE_TASK, json!({"model": "model.glb"}), "jobs/prep");
        assert_eq!(prepared.artefacts[0].role, "topology");
        let bundle = json_of(dir.path(), &prepared.artefacts[0].path);
        assert_eq!(bundle["format"], FORMAT);
        assert_eq!(bundle["model"], "model.glb");
        assert!(bundle.get("drawings").is_none(), "not drawn yet");
        let requests = bundle["requests"].as_array().unwrap();
        let count = |role: &str| requests.iter().filter(|r| r["role"] == role).count();
        assert_eq!((count("cage"), count("contour"), count("front")), (9, 3, 1));
        assert_eq!(requests.last().unwrap()["size"], 1024);

        let request = json!({"topology": prepared.artefacts[0].path, "seed": 3});
        let drawn = run(dir.path(), IMAGE_TASK, request, "jobs/img");
        assert_eq!(drawn.artefacts[0].role, "topology");
        let bundle = json_of(dir.path(), &drawn.artefacts[0].path);
        let drawings = bundle["drawings"].as_array().unwrap();
        assert_eq!(drawings.len(), 13);
        assert!(drawings.iter().all(|d| dir.path().join(d["picture"].as_str().unwrap()).is_file()));
        assert_eq!(drawn.metadata["seed"], 3);

        let built =
            run(dir.path(), BUILD_TASK, json!({"topology": drawn.artefacts[0].path}), "jobs/build");
        let roles: Vec<_> = built.artefacts.iter().map(|a| a.role.as_str()).collect();
        assert_eq!(
            roles,
            [
                "topology_mesh",
                "topology_report",
                "topology_windows",
                "topology_windows",
                "topology_windows"
            ]
        );
        assert_eq!(built.artefacts[0].media_type, "model/obj");
        assert!(built.artefacts[2].path.ends_with("windows_6.png"));
        let picture = std::fs::read(dir.path().join(&built.artefacts[2].path)).unwrap();
        assert!(picture.starts_with(b"\x89PNG"));
    }

    #[test]
    fn the_report_is_true_of_the_mesh() {
        let dir = data_dir();
        let bundle = drawn(dir.path());
        let built = run(dir.path(), BUILD_TASK, json!({"topology": bundle}), "jobs/build");
        let text = std::fs::read_to_string(dir.path().join(&built.artefacts[0].path)).unwrap();
        assert!(text.lines().all(|line| line.starts_with(['v', 'f', '#'])), "v and f lines only");
        let (vertices, faces) = read_obj(&text);
        let report = json_of(dir.path(), &built.artefacts[1].path);
        assert_eq!(report["format"], REPORT_FORMAT);
        assert_eq!(report["model"], "model.glb");
        assert_eq!(report["quads"], faces.len());
        assert_eq!(report["vertices"], vertices);
        assert!(faces.iter().all(|face| face.len() == 4));
        assert_eq!(faces.len(), 5 * CELLS * CELLS);
        assert_eq!(report["valid"], true);
        assert_eq!(
            report["checks"],
            json!({
                "all_quads": true, "one_rim": true, "connected": true, "manifold": true,
                "crossings": 0, "folded": 0
            })
        );
        // The four top corners of the cube meet three quads; the bottom ones are on the rim.
        assert_eq!(report["irregular_vertices"], 4);
        assert!(report["distance_p95"].as_f64().unwrap() > 0.0);

        // Every loop is a closed path along edges of the mesh.
        let mut edges = std::collections::HashSet::new();
        for face in &faces {
            for i in 0..4 {
                let (a, b) = (face[i], face[(i + 1) % 4]);
                edges.insert((a.min(b), a.max(b)));
            }
        }
        let loops = report["loops"].as_array().unwrap();
        for found in loops {
            let ids: Vec<u32> =
                found.as_array().unwrap().iter().map(|v| v.as_u64().unwrap() as u32).collect();
            assert!(ids.len() >= 3);
            for i in 0..ids.len() {
                let (a, b) = (ids[i], ids[(i + 1) % ids.len()]);
                assert!(edges.contains(&(a.min(b), a.max(b))), "{a}-{b} is not an edge");
            }
        }

        // The proposal leaves the mouth out, and says so.
        let rings = report["rings"].as_array().unwrap();
        let names: Vec<_> = rings.iter().map(|ring| ring["name"].as_str().unwrap()).collect();
        assert_eq!(names, RING_NAMES);
        let mouth = &rings[4];
        assert_eq!((mouth["disabled"].clone(), mouth["loops"].clone()), (json!(true), json!(0)));
        assert_eq!(report["warnings"], json!([PROPOSAL_WARNING]));
        let counted: u64 = rings.iter().map(|ring| ring["loops"].as_u64().unwrap()).sum();
        assert_eq!(counted as usize, loops.len());
        assert_eq!(built.metadata["loops"], loops.len());
        assert!(
            rings.iter().all(|ring| (0.0..=1.0).contains(&ring["confidence"].as_f64().unwrap()))
        );
    }

    #[test]
    fn a_ring_switched_off_comes_back_with_no_loop_and_the_mouth_can_be_switched_on() {
        let dir = data_dir();
        let bundle = drawn(dir.path());
        let first = run(dir.path(), BUILD_TASK, json!({"topology": bundle}), "jobs/first");
        let report = json_of(dir.path(), &first.artefacts[1].path);
        // The rings as the interface sends them back: the report's, without what it measured.
        let mut rings: Vec<Value> = report["rings"]
            .as_array()
            .unwrap()
            .iter()
            .map(|ring| {
                let mut ring = ring.clone();
                let ring_map = ring.as_object_mut().unwrap();
                ring_map.remove("confidence");
                ring_map.remove("loops");
                ring
            })
            .collect();
        rings[0]["disabled"] = json!(true);
        rings[4]["disabled"] = json!(false);
        let request = json!({"topology": bundle, "rings": rings});
        let again = run(dir.path(), BUILD_TASK, request, "jobs/again");
        let corrected = json_of(dir.path(), &again.artefacts[1].path);
        assert_eq!(corrected["rings"][0]["disabled"], true);
        assert_eq!(corrected["rings"][0]["loops"], 0);
        assert_eq!(corrected["rings"][4]["loops"], 1);
        assert_eq!(corrected["rings"][0]["confidence"], report["rings"][0]["confidence"]);
        assert_eq!(
            corrected["warnings"],
            json!(["left eye: its ring was switched off, no loop was made round it"])
        );
        let before = report["loops"].as_array().unwrap().len();
        assert_eq!(corrected["loops"].as_array().unwrap().len(), before - 2 + 1);
    }

    #[test]
    fn a_window_that_leaves_the_model_gives_a_report_to_correct_and_no_mesh() {
        let dir = data_dir();
        let bundle = drawn(dir.path());
        let mut ring = serde_json::to_value(&proposal()[0].0).unwrap();
        ring["centre"] = json!([10, 458]);
        let request = json!({"topology": bundle, "rings": [ring]});
        let refused = run(dir.path(), BUILD_TASK, request, "jobs/refused");
        assert!(refused.artefacts.iter().all(|artefact| artefact.role != "topology_mesh"));
        let report = json_of(dir.path(), &refused.artefacts[0].path);
        let refusal = report["refusal"].as_str().expect("a refusal");
        assert!(refusal.contains("view 6") && refusal.contains("left eye"), "{refusal}");
        assert_eq!(report["valid"], false);
        assert_eq!(report["checks"], Value::Null);
        assert_eq!(report["rings"][0]["centre"], json!([10.0, 458.0]));
        // Switched off, the same window is no reason to refuse.
        ring["disabled"] = json!(true);
        let request = json!({"topology": bundle, "rings": [ring]});
        let made = run(dir.path(), BUILD_TASK, request, "jobs/made");
        assert_eq!(made.artefacts[0].role, "topology_mesh");
        assert_eq!(json_of(dir.path(), &made.artefacts[1].path)["refusal"], Value::Null);
    }

    #[test]
    fn a_bundle_not_yet_drawn_cannot_be_built() {
        let dir = data_dir();
        let prepared = run(dir.path(), PREPARE_TASK, json!({"model": "model.glb"}), "jobs/prep");
        let request = json!({"topology": prepared.artefacts[0].path});
        let params = TaskParams::parse(BUILD_TASK, &request, dir.path(), None).unwrap();
        let error = params.write_outputs(dir.path(), Path::new("jobs/build")).err().unwrap();
        assert!(error.to_string().contains("not drawn"), "{error}");
    }

    #[test]
    fn parse_refuses_bad_paths_rings_and_unknown_fields() {
        let dir = data_dir();
        let bundle = drawn(dir.path());
        let good = serde_json::to_value(&proposal()[0].0).unwrap();
        let with = |key: &str, value: Value| {
            let mut ring = good.clone();
            ring[key] = value;
            json!({"topology": bundle, "rings": [ring]})
        };
        for (task, request) in [
            (PREPARE_TASK, json!({"model": "../model.glb"})),
            (PREPARE_TASK, json!({"model": "missing.glb"})),
            (PREPARE_TASK, json!({"source_model": "model.glb"})),
            (IMAGE_TASK, json!({"topology": "/etc/passwd"})),
            (BUILD_TASK, json!({"topology": "missing.json"})),
            (BUILD_TASK, with("name", json!("nose"))),
            (BUILD_TASK, with("view", json!(3))),
            (BUILD_TASK, with("axes", json!([0, 10]))),
            (BUILD_TASK, with("scales", json!([]))),
            (BUILD_TASK, with("confidence", json!(0.5))),
            (BUILD_TASK, json!({"topology": bundle, "rings": [good, good]})),
        ] {
            assert!(TaskParams::parse(task, &request, dir.path(), None).is_err(), "{request}");
        }
    }

    #[test]
    fn the_tasks_are_advertised_with_their_models() {
        use crate::profile::{Profile, ProfileKind};
        use glaise_protocol::common::Lane;
        let shape = Profile::new(ProfileKind::Shape);
        let task = |name| shape.manifest.tasks.iter().find(|t| t.name == name).unwrap();
        assert_eq!(task(PREPARE_TASK).model.as_deref(), Some(PREPARE_MODEL));
        assert_eq!(task(PREPARE_TASK).params_schema["required"], json!(["model"]));
        // The `model` of the preparation is the file studied, not a choice of model.
        assert!(task(PREPARE_TASK).models.is_empty());
        assert_eq!(task(BUILD_TASK).lane, Lane::Cpu);
        assert_eq!(task(BUILD_TASK).model, None);
        let image = Profile::new(ProfileKind::Image);
        let drawing = image.manifest.tasks.iter().find(|t| t.name == IMAGE_TASK).unwrap();
        assert_eq!(drawing.params_schema["required"], json!(["topology"]));
        assert!(drawing.models.len() > 1, "the image models a user can choose from");
    }
}
