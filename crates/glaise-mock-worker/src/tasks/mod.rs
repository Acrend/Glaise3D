//! What each task simulates (its stages) and the files it writes.
//!
//! A task is described by its typed parameters: parsing the JSON into them is the whole
//! validation, so a parameter the task does not know is an error, not something ignored.

pub mod animation;
pub mod assembly;
pub mod cloth;
pub mod head;
pub mod image;
pub mod project;
pub mod redraw;
pub mod repaint;
pub mod review;
pub mod rig;
pub mod shape;
pub mod topology;

use std::io;
use std::path::{Component, Path, PathBuf};

use glaise_protocol::common::{Artefact, ErrorCode, ErrorInfo};
use serde::Deserialize;
use serde_json::{Map, Value};

/// One stage of a job. Its duration at speed 1 is split evenly between its steps.
#[derive(Debug, Clone, Copy)]
pub struct Stage {
    pub name: &'static str,
    pub label: &'static str,
    /// Number of steps shown in the progress; 0 for a stage that is a single wait.
    pub steps: u32,
    pub millis: u64,
}

/// The mock-only parameter that makes a job fail halfway, to test the failure paths.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SimulatedFailure {
    OutOfMemory,
    Internal,
}

impl SimulatedFailure {
    pub fn error_code(self) -> ErrorCode {
        match self {
            Self::OutOfMemory => ErrorCode::OutOfMemory,
            Self::Internal => ErrorCode::Internal,
        }
    }
}

/// Files and facts a task produced.
pub struct Output {
    pub artefacts: Vec<Artefact>,
    pub metadata: Map<String, Value>,
}

/// Validated parameters of one of the tasks.
#[derive(Debug, Clone)]
pub enum TaskParams {
    Image(image::Params),
    Redraw(redraw::Params),
    Shape(shape::Params),
    ShapeExport(shape::ExportParams),
    Repaint(repaint::Params),
    Project(project::Params),
    HeadCut(head::CutParams),
    HeadImage(head::BundleParams),
    HeadProject(head::BundleParams),
    TopologyPrepare(topology::PrepareParams),
    TopologyImage(topology::ImageParams),
    TopologyBuild(topology::BuildParams),
    Review(review::Params),
    ModelReview(review::ModelParams),
    Rig(rig::Params),
    Animation(animation::Params),
    Place(assembly::PlaceParams),
    Merge(assembly::MergeParams),
    Garment(cloth::GarmentParams),
    ClothSimulate(cloth::SimulateParams),
}

impl TaskParams {
    /// Parse and check `params` for `task`. The error is a message for the caller.
    pub fn parse(
        task: &str,
        params: &Value,
        data_dir: &Path,
        model: Option<&str>,
    ) -> Result<Self, String> {
        match task {
            image::TASK => image::Params::parse(params).map(Self::Image),
            redraw::EDIT_TASK | redraw::CHARACTER_TASK | redraw::VIEW_TASK | redraw::PIECE_TASK => {
                redraw::Params::parse(task, params, data_dir).map(Self::Redraw)
            }
            shape::TASK => shape::Params::parse(params, data_dir).map(Self::Shape),
            shape::EXPORT_TASK => {
                shape::ExportParams::parse(params, data_dir).map(Self::ShapeExport)
            }
            repaint::TASK => repaint::Params::parse(params, data_dir, model).map(Self::Repaint),
            project::TASK => project::Params::parse(params, data_dir).map(Self::Project),
            head::CUT_TASK => head::CutParams::parse(params, data_dir).map(Self::HeadCut),
            head::IMAGE_TASK => head::BundleParams::parse(params, data_dir).map(Self::HeadImage),
            head::PROJECT_TASK => {
                head::BundleParams::parse(params, data_dir).map(Self::HeadProject)
            }
            topology::PREPARE_TASK => {
                topology::PrepareParams::parse(params, data_dir).map(Self::TopologyPrepare)
            }
            topology::IMAGE_TASK => {
                topology::ImageParams::parse(params, data_dir).map(Self::TopologyImage)
            }
            topology::BUILD_TASK => {
                topology::BuildParams::parse(params, data_dir).map(Self::TopologyBuild)
            }
            review::TASK => review::Params::parse(params, data_dir).map(Self::Review),
            review::MODEL_TASK => {
                review::ModelParams::parse(params, data_dir).map(Self::ModelReview)
            }
            rig::TASK => rig::Params::parse(params, data_dir).map(Self::Rig),
            animation::TASK => animation::Params::parse(params, data_dir).map(Self::Animation),
            assembly::PLACE_TASK => assembly::PlaceParams::parse(params, data_dir).map(Self::Place),
            assembly::MERGE_TASK => assembly::MergeParams::parse(params, data_dir).map(Self::Merge),
            cloth::GARMENT_TASK => cloth::GarmentParams::parse(params, data_dir).map(Self::Garment),
            cloth::SIMULATE_TASK => {
                cloth::SimulateParams::parse(params, data_dir).map(Self::ClothSimulate)
            }
            other => Err(format!("unknown task `{other}`")),
        }
    }

    pub fn stages(&self) -> Vec<Stage> {
        match self {
            Self::Image(_) | Self::Redraw(_) | Self::HeadImage(_) => image::stages(),
            Self::HeadCut(_) => head::cut_stages(),
            Self::HeadProject(_) => head::project_stages(),
            Self::TopologyPrepare(_) => topology::prepare_stages(),
            Self::TopologyImage(_) => topology::image_stages(),
            Self::TopologyBuild(_) => topology::build_stages(),
            Self::Shape(_) => shape::stages(),
            Self::ShapeExport(_) => shape::export_stages(),
            Self::Repaint(p) => p.stages(),
            Self::Project(_) => project::stages(),
            Self::Review(_) | Self::ModelReview(_) => review::stages(),
            Self::Rig(p) => p.stages(),
            Self::Animation(p) => p.stages(),
            Self::Place(_) => assembly::place_stages(),
            Self::Merge(_) => assembly::merge_stages(),
            Self::Garment(p) => p.stages(),
            Self::ClothSimulate(p) => p.stages(),
        }
    }

    /// A reason not to start the job at all, which the worker reports as its failure.
    pub fn refusal(&self, data_dir: &Path) -> Option<ErrorInfo> {
        match self {
            Self::Animation(p) => p.refusal(data_dir),
            Self::Repaint(p) => p.refusal(data_dir),
            Self::Project(p) => p.refusal(data_dir),
            Self::Shape(p) => p.refusal(data_dir),
            Self::ShapeExport(p) => p.refusal(data_dir),
            Self::TopologyBuild(p) => p.refusal(),
            _ => None,
        }
    }

    pub fn simulate_failure(&self) -> Option<SimulatedFailure> {
        match self {
            Self::Image(p) => p.simulate_failure,
            Self::Redraw(p) => p.simulate_failure,
            Self::Shape(p) => p.simulate_failure,
            Self::ShapeExport(p) => p.simulate_failure,
            Self::Repaint(p) => p.simulate_failure,
            Self::Project(p) => p.simulate_failure,
            Self::HeadCut(p) => p.simulate_failure,
            Self::HeadImage(p) | Self::HeadProject(p) => p.simulate_failure,
            Self::TopologyPrepare(p) => p.simulate_failure,
            Self::TopologyImage(p) => p.simulate_failure,
            Self::TopologyBuild(p) => p.simulate_failure,
            Self::Review(p) => p.simulate_failure,
            Self::ModelReview(p) => p.simulate_failure,
            Self::Rig(p) => p.simulate_failure,
            Self::Animation(p) => p.simulate_failure,
            Self::Place(p) => p.simulate_failure,
            Self::Merge(p) => p.simulate_failure,
            Self::Garment(p) => p.simulate_failure,
            Self::ClothSimulate(p) => p.simulate_failure,
        }
    }

    /// How long the request asked the whole job to last, in seconds, if it did.
    pub fn simulate_seconds(&self) -> Option<f64> {
        match self {
            Self::Image(p) => p.simulate_seconds,
            _ => None,
        }
    }

    /// Write the task's files below `data_dir/output_dir`.
    pub fn write_outputs(&self, data_dir: &Path, output_dir: &Path) -> io::Result<Output> {
        let absolute = data_dir.join(output_dir);
        std::fs::create_dir_all(&absolute)?;
        match self {
            Self::Image(p) => p.write(&absolute, output_dir),
            Self::Redraw(p) => p.write(&absolute, output_dir),
            Self::Shape(p) => p.write(data_dir, &absolute, output_dir),
            Self::ShapeExport(p) => p.write(data_dir, &absolute, output_dir),
            Self::Repaint(p) => p.write(data_dir, &absolute, output_dir),
            Self::Project(p) => p.write(data_dir, &absolute, output_dir),
            Self::HeadCut(p) => p.write(data_dir, &absolute, output_dir),
            Self::HeadImage(p) => p.redraw(data_dir, &absolute, output_dir),
            Self::HeadProject(p) => p.project(data_dir, &absolute, output_dir),
            Self::TopologyPrepare(p) => p.write(data_dir, &absolute, output_dir),
            Self::TopologyImage(p) => p.write(data_dir, &absolute, output_dir),
            Self::TopologyBuild(p) => p.write(data_dir, &absolute, output_dir),
            Self::Review(p) => p.write(),
            Self::ModelReview(p) => p.write(),
            Self::Rig(p) => p.write(data_dir, &absolute, output_dir),
            Self::Animation(p) => p.write(data_dir, &absolute, output_dir),
            Self::Place(p) => p.write(&absolute, output_dir),
            Self::Merge(p) => p.write(&absolute, output_dir),
            Self::Garment(p) => p.write(data_dir, &absolute, output_dir),
            Self::ClothSimulate(p) => p.write(data_dir, &absolute, output_dir),
        }
    }
}

/// Check that `path` stays inside the directory it is joined to: relative, no `..`.
///
/// The worker writes where the control plane says, so this is what keeps it inside the data
/// directory.
pub fn safe_relative(path: &str) -> Result<PathBuf, String> {
    let candidate = Path::new(path);
    let clean =
        !path.is_empty() && candidate.components().all(|c| matches!(c, Component::Normal(_)));
    if clean {
        Ok(candidate.to_path_buf())
    } else {
        Err(format!("`{path}` must be a relative path without `..`"))
    }
}

/// Artefact path as the protocol wants it: relative to the data directory, with `/` separators.
fn artefact_path(output_dir: &Path, file: &str) -> String {
    output_dir.join(file).to_string_lossy().replace('\\', "/")
}

/// FNV-1a: a hash that is the same on every platform and release, unlike `DefaultHasher`.
pub fn fnv1a(text: &str) -> u64 {
    text.bytes()
        .fold(0xcbf2_9ce4_8422_2325, |h, b| (h ^ u64::from(b)).wrapping_mul(0x0000_0100_0000_01b3))
}

/// The seed used when the request gives none. Seeds are 32-bit, as in the image tools people
/// already know, and because a larger integer does not survive a round trip through JavaScript:
/// the interface would show, and send back, a different number.
pub fn default_seed(text: &str) -> u32 {
    fnv1a(text) as u32
}

/// Small deterministic random generator (SplitMix64): same seed, same pictures and shapes.
pub struct Rng(u64);

impl Rng {
    pub fn new(seed: u64) -> Self {
        Self(seed)
    }

    pub fn next_u64(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }

    /// A float in `[0, 1)`.
    pub fn unit(&mut self) -> f32 {
        (self.next_u64() >> 40) as f32 / (1u64 << 24) as f32
    }

    /// An integer in `[0, n)`.
    pub fn below(&mut self, n: u32) -> u32 {
        (self.next_u64() % u64::from(n)) as u32
    }
}

/// Hue in degrees, saturation and lightness in `[0, 1]`, to RGB in `[0, 1]`.
pub fn hsl_to_rgb(hue: f32, saturation: f32, lightness: f32) -> [f32; 3] {
    let c = (1.0 - (2.0 * lightness - 1.0).abs()) * saturation;
    let h = hue.rem_euclid(360.0) / 60.0;
    let x = c * (1.0 - (h % 2.0 - 1.0).abs());
    let (r, g, b) = match h as u32 {
        0 => (c, x, 0.0),
        1 => (x, c, 0.0),
        2 => (0.0, c, x),
        3 => (0.0, x, c),
        4 => (x, 0.0, c),
        _ => (c, 0.0, x),
    };
    let m = lightness - c / 2.0;
    [r + m, g + m, b + m]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn safe_relative_accepts_plain_paths_only() {
        assert!(safe_relative("jobs/42").is_ok());
        assert!(safe_relative("").is_err());
        assert!(safe_relative("/etc").is_err());
        assert!(safe_relative("jobs/../../x").is_err());
        assert!(safe_relative("..").is_err());
    }

    #[test]
    fn rng_is_deterministic_and_in_range() {
        let (mut a, mut b) = (Rng::new(7), Rng::new(7));
        for _ in 0..100 {
            let u = a.unit();
            assert_eq!(u, b.unit());
            assert!((0.0..1.0).contains(&u));
        }
        assert!(Rng::new(1).below(5) < 5);
    }

    #[test]
    fn hsl_primaries() {
        let red = hsl_to_rgb(0.0, 1.0, 0.5);
        assert!((red[0] - 1.0).abs() < 1e-6 && red[1].abs() < 1e-6 && red[2].abs() < 1e-6);
    }
}
