//! The three workers this crate can pretend to be, and the manifest of each.

use clap::ValueEnum;
use glaise_protocol::common::{Lane, MemoryNeed};
use glaise_protocol::worker::{
    CommercialUse, Licence, ModelDescriptor, PROTOCOL, TaskDescriptor, WorkerManifest,
};

use crate::tasks::{image, review, shape};

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
pub enum ProfileKind {
    /// Text to image, like the real image worker.
    Image,
    /// Image to 3D shape, like the real shape worker.
    Shape,
    /// Quality review of a picture, like the real judge worker.
    Judge,
}

/// A profile with its manifest, built once at start-up.
#[derive(Debug, Clone)]
pub struct Profile {
    pub kind: ProfileKind,
    pub manifest: WorkerManifest,
}

impl Profile {
    pub fn new(kind: ProfileKind) -> Self {
        Self { kind, manifest: manifest(kind) }
    }

    /// The only model of the worker. Every profile offers exactly one.
    pub fn model(&self) -> &ModelDescriptor {
        &self.manifest.models[0]
    }
}

pub fn manifest(kind: ProfileKind) -> WorkerManifest {
    let gpu_task = |name: &str, title: &str, model: &str, params_schema| TaskDescriptor {
        name: name.into(),
        title: title.into(),
        lane: Lane::Gpu,
        model: Some(model.into()),
        params_schema,
    };
    let (name, tasks, model) = match kind {
        ProfileKind::Image => (
            "image",
            vec![gpu_task(
                image::TASK,
                "Generate an image from a text prompt",
                image::MODEL,
                image::schema(),
            )],
            image_model(),
        ),
        ProfileKind::Shape => (
            "shape",
            vec![
                gpu_task(
                    shape::TASK,
                    "Generate a textured 3D shape from an image",
                    shape::MODEL,
                    shape::schema(),
                ),
                gpu_task(
                    shape::EXPORT_TASK,
                    "Export a 3D model again",
                    shape::MODEL,
                    shape::export_schema(),
                ),
            ],
            shape_model(),
        ),
        ProfileKind::Judge => (
            "judge",
            vec![
                gpu_task(
                    review::TASK,
                    "Review a picture, criterion by criterion",
                    review::MODEL,
                    review::schema(),
                ),
                gpu_task(
                    review::MODEL_TASK,
                    "Review a 3D model on the board of its views",
                    review::MODEL,
                    review::model_schema(),
                ),
            ],
            judge_model(),
        ),
    };
    WorkerManifest {
        protocol: PROTOCOL,
        name: name.into(),
        simulated: true,
        tasks,
        models: vec![model],
    }
}

// The memory figures below are illustrative: they are plausible for the real models, not
// measurements of anything this worker does.

fn image_model() -> ModelDescriptor {
    ModelDescriptor {
        id: image::MODEL.into(),
        title: "FLUX 3 Klein (simulated)".into(),
        licence: Licence {
            name: "FLUX Non-Commercial License".into(),
            url: None,
            commercial_use: CommercialUse::Conditional,
        },
        memory: MemoryNeed { vram_mb: 11_800, ram_mb: 40_000 },
        parked_ram_mb: 20_000,
    }
}

fn shape_model() -> ModelDescriptor {
    ModelDescriptor {
        id: shape::MODEL.into(),
        title: "TRELLIS.2-4B (simulated)".into(),
        licence: Licence { name: "MIT".into(), url: None, commercial_use: CommercialUse::Allowed },
        memory: MemoryNeed { vram_mb: 11_400, ram_mb: 23_800 },
        parked_ram_mb: 21_000,
    }
}

fn judge_model() -> ModelDescriptor {
    ModelDescriptor {
        id: review::MODEL.into(),
        title: "Qwen3.5 9B (simulated)".into(),
        licence: Licence {
            name: "Apache-2.0".into(),
            url: None,
            commercial_use: CommercialUse::Allowed,
        },
        memory: MemoryNeed { vram_mb: 10_300, ram_mb: 2_300 },
        parked_ram_mb: 0,
    }
}
