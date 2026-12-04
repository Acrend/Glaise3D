//! The two workers this crate can pretend to be, and the manifest of each.

use clap::ValueEnum;
use glaise_protocol::common::{Lane, MemoryNeed};
use glaise_protocol::worker::{
    CommercialUse, Licence, ModelDescriptor, PROTOCOL, TaskDescriptor, WorkerManifest,
};

use crate::tasks::{image, shape};

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
pub enum ProfileKind {
    /// Text to image, like the real image worker.
    Image,
    /// Image to 3D shape, like the real shape worker.
    Shape,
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
    let (name, task, model) = match kind {
        ProfileKind::Image => (
            "image",
            TaskDescriptor {
                name: image::TASK.into(),
                title: "Generate an image from a text prompt".into(),
                lane: Lane::Gpu,
                model: Some(image::MODEL.into()),
                params_schema: image::schema(),
            },
            image_model(),
        ),
        ProfileKind::Shape => (
            "shape",
            TaskDescriptor {
                name: shape::TASK.into(),
                title: "Generate a textured 3D shape from an image".into(),
                lane: Lane::Gpu,
                model: Some(shape::MODEL.into()),
                params_schema: shape::schema(),
            },
            shape_model(),
        ),
    };
    WorkerManifest {
        protocol: PROTOCOL,
        name: name.into(),
        simulated: true,
        tasks: vec![task],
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
