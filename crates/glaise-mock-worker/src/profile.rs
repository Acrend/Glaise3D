//! The workers this crate can pretend to be, and the manifest of each.

use clap::ValueEnum;
use glaise_protocol::common::{Lane, MemoryNeed};
use glaise_protocol::worker::{
    CommercialUse, Licence, ModelDescriptor, PROTOCOL, TaskDescriptor, WorkerManifest,
};

use crate::tasks::{animation, assembly, image, redraw, review, rig, shape};

#[derive(Debug, Clone, Copy, PartialEq, Eq, ValueEnum)]
pub enum ProfileKind {
    /// Text to image, like the real image worker.
    Image,
    /// Image to 3D shape, like the real shape worker.
    Shape,
    /// Quality review of a picture, like the real judge worker.
    Judge,
    /// Skeleton and skin weights for a 3D model, like the real rig worker.
    Rig,
    /// A clip for a rigged model from a sentence, like the real animation worker.
    Animation,
    /// Placing and merging the pieces of a character, like the real assembly worker: no model.
    Assembly,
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

    /// The only model of the worker, for the profiles that have one.
    pub fn model(&self) -> Option<&ModelDescriptor> {
        self.manifest.models.first()
    }
}

pub fn manifest(kind: ProfileKind) -> WorkerManifest {
    let gpu_task = |name: &str, title: &str, model: &str, params_schema| TaskDescriptor {
        name: name.into(),
        title: title.into(),
        lane: Lane::Gpu,
        model: Some(model.into()),
        params_schema,
        starts_creation: false,
    };
    let (name, tasks, model) = match kind {
        ProfileKind::Image => (
            "image",
            vec![
                gpu_task(
                    image::TASK,
                    "Generate an image from a text prompt",
                    image::MODEL,
                    image::schema(),
                ),
                // A picture redrawn from another is a new entry of the library; another view
                // of a character stays with its front picture.
                TaskDescriptor {
                    starts_creation: true,
                    ..gpu_task(
                        redraw::EDIT_TASK,
                        "Edit a picture by an instruction",
                        image::MODEL,
                        redraw::schema(redraw::EDIT_TASK),
                    )
                },
                TaskDescriptor {
                    starts_creation: true,
                    ..gpu_task(
                        redraw::CHARACTER_TASK,
                        "Draw a character from a photograph, front view",
                        image::MODEL,
                        redraw::schema(redraw::CHARACTER_TASK),
                    )
                },
                gpu_task(
                    redraw::VIEW_TASK,
                    "Draw another view of a character",
                    image::MODEL,
                    redraw::schema(redraw::VIEW_TASK),
                ),
                TaskDescriptor {
                    starts_creation: true,
                    ..gpu_task(
                        redraw::PIECE_TASK,
                        "Draw one piece of a character",
                        image::MODEL,
                        redraw::schema(redraw::PIECE_TASK),
                    )
                },
            ],
            Some(image_model()),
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
            Some(shape_model()),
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
            Some(judge_model()),
        ),
        ProfileKind::Rig => (
            "rig",
            vec![gpu_task(
                rig::TASK,
                "Give a 3D model a skeleton and skin weights",
                rig::MODEL,
                rig::schema(),
            )],
            Some(rig_model()),
        ),
        ProfileKind::Animation => (
            "animation",
            vec![gpu_task(
                animation::TASK,
                "Animate a rigged model from a sentence",
                animation::MODEL,
                animation::schema(),
            )],
            Some(animation_model()),
        ),
        ProfileKind::Assembly => {
            let cpu_task = |name: &str, title: &str, params_schema| TaskDescriptor {
                name: name.into(),
                title: title.into(),
                lane: Lane::Cpu,
                model: None,
                params_schema,
                starts_creation: false,
            };
            let tasks = vec![
                cpu_task(
                    assembly::PLACE_TASK,
                    "Place the pieces of a character",
                    assembly::place_schema(),
                ),
                cpu_task(
                    assembly::MERGE_TASK,
                    "Merge the pieces of a character into one model",
                    assembly::merge_schema(),
                ),
            ];
            ("assembly", tasks, None)
        }
    };
    WorkerManifest {
        protocol: PROTOCOL,
        name: name.into(),
        simulated: true,
        tasks,
        models: model.into_iter().collect(),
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
        reduced_memory: None,
        download_mb: Some(8_000),
    }
}

fn shape_model() -> ModelDescriptor {
    ModelDescriptor {
        id: shape::MODEL.into(),
        title: "TRELLIS.2-4B (simulated)".into(),
        licence: Licence { name: "MIT".into(), url: None, commercial_use: CommercialUse::Allowed },
        memory: MemoryNeed { vram_mb: 11_400, ram_mb: 23_800 },
        parked_ram_mb: 21_000,
        reduced_memory: None,
        download_mb: Some(13_000),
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
        reduced_memory: None,
        download_mb: Some(6_000),
    }
}

fn rig_model() -> ModelDescriptor {
    ModelDescriptor {
        id: rig::MODEL.into(),
        title: "SkinTokens (simulated)".into(),
        licence: Licence { name: "MIT".into(), url: None, commercial_use: CommercialUse::Allowed },
        memory: MemoryNeed { vram_mb: 9_000, ram_mb: 12_000 },
        parked_ram_mb: 0,
        reduced_memory: None,
        download_mb: Some(4_000),
    }
}

fn animation_model() -> ModelDescriptor {
    ModelDescriptor {
        id: animation::MODEL.into(),
        title: "UniMate (simulated)".into(),
        licence: Licence {
            name: "CC BY-NC 4.0".into(),
            url: Some("https://creativecommons.org/licenses/by-nc/4.0/".into()),
            commercial_use: CommercialUse::Forbidden,
        },
        memory: MemoryNeed { vram_mb: 8_000, ram_mb: 12_000 },
        parked_ram_mb: 0,
        reduced_memory: None,
        download_mb: Some(3_000),
    }
}
