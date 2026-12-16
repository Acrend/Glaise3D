//! The workers this crate can pretend to be, and the manifest of each.

use clap::ValueEnum;
use glaise_protocol::common::{Lane, MemoryNeed};
use glaise_protocol::worker::{
    CommercialUse, Licence, ModelDescriptor, PROTOCOL, ParamNeed, TaskDescriptor, WorkerManifest,
};
use serde_json::json;

use crate::tasks::{
    animation, assembly, cloth, head, image, project, redraw, repaint, review, rig, shape, topology,
};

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

    /// Look up a model by id, or return the worker default when no id was given.
    pub fn model(&self, id: Option<&str>) -> Option<&ModelDescriptor> {
        match id {
            Some(id) => self.manifest.models.iter().find(|model| model.id == id),
            None => self.manifest.models.first(),
        }
    }
}

pub fn manifest(kind: ProfileKind) -> WorkerManifest {
    let gpu_task = |name: &str, title: &str, model: &str, params_schema| TaskDescriptor {
        name: name.into(),
        title: title.into(),
        lane: Lane::Gpu,
        model: Some(model.into()),
        models: Vec::new(),
        params_schema,
        starts_creation: false,
    };
    let (name, mut tasks, models) = match kind {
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
                gpu_task(
                    head::IMAGE_TASK,
                    "Draw the head of a 3D character again",
                    image::MODEL,
                    head::bundle_schema(true),
                ),
                gpu_task(
                    topology::IMAGE_TASK,
                    "Draw over the renders of a head for its topology study",
                    image::MODEL,
                    topology::image_schema(),
                ),
            ],
            image_models(),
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
                gpu_task(
                    repaint::TASK,
                    "Paint a 3D model again from its picture",
                    repaint::MODEL,
                    repaint::schema(),
                ),
                gpu_task(
                    project::TASK,
                    "Project the picture onto a 3D model",
                    project::MODEL,
                    project::schema(),
                ),
                gpu_task(
                    head::CUT_TASK,
                    "Cut the head of a character",
                    head::MODEL,
                    head::cut_schema(),
                ),
                gpu_task(
                    head::PROJECT_TASK,
                    "Lay the redrawn head onto the model",
                    head::MODEL,
                    head::bundle_schema(false),
                ),
                gpu_task(
                    topology::PREPARE_TASK,
                    "Prepare the topology study of a head",
                    topology::PREPARE_MODEL,
                    topology::prepare_schema(),
                ),
                // The build reads drawings and makes quads: no model, no GPU.
                TaskDescriptor {
                    lane: Lane::Cpu,
                    model: None,
                    ..gpu_task(
                        topology::BUILD_TASK,
                        "Build the quad mesh of a head from its drawings",
                        topology::PREPARE_MODEL,
                        topology::build_schema(),
                    )
                },
            ],
            shape_models(),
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
            judge_models(),
        ),
        ProfileKind::Rig => (
            "rig",
            vec![gpu_task(
                rig::TASK,
                "Give a 3D model a skeleton and skin weights",
                rig::MODEL,
                rig::schema(),
            )],
            rig_models(),
        ),
        ProfileKind::Animation => {
            // The clothes need no model and run on the CPU, like the real worker's.
            let cpu_task = |name: &str, title: &str, params_schema| TaskDescriptor {
                name: name.into(),
                title: title.into(),
                lane: Lane::Cpu,
                model: None,
                models: Vec::new(),
                params_schema,
                starts_creation: false,
            };
            let tasks = vec![
                gpu_task(
                    animation::TASK,
                    "Animate a rigged model from a sentence",
                    animation::MODEL,
                    animation::schema(),
                ),
                cpu_task(
                    cloth::GARMENT_TASK,
                    "Cut a garment to the body of a rigged model",
                    cloth::garment_schema(),
                ),
                cpu_task(
                    cloth::SIMULATE_TASK,
                    "Simulate garments on a clip",
                    cloth::simulate_schema(),
                ),
            ];
            ("animation", tasks, vec![animation_model()])
        }
        ProfileKind::Assembly => {
            let cpu_task = |name: &str, title: &str, params_schema| TaskDescriptor {
                name: name.into(),
                title: title.into(),
                lane: Lane::Cpu,
                model: None,
                models: Vec::new(),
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
            ("assembly", tasks, Vec::new())
        }
    };
    for task in &mut tasks {
        // The default model determines which role this task can run with.
        let Some(role) = task
            .model
            .as_ref()
            .and_then(|id| models.iter().find(|model| &model.id == id))
            .and_then(|model| model.role.as_ref())
        else {
            continue;
        };
        let choices: Vec<_> = models
            .iter()
            .filter(|model| model.role.as_ref() == Some(role))
            .map(|model| model.id.clone())
            .collect();
        if choices.len() > 1 {
            task.models = choices;
            task.params_schema["properties"]["model"] = json!({
                "type": "string",
                "enum": task.models,
                "default": task.model,
                "description": "Model to run this task with.",
            });
        }
    }
    WorkerManifest { protocol: PROTOCOL, name: name.into(), simulated: true, tasks, models }
}

// The memory figures below are illustrative: they are plausible for the real models, not
// measurements of anything this worker does.

fn image_models() -> Vec<ModelDescriptor> {
    let base = ModelDescriptor {
        id: image::MODEL.into(),
        title: "FLUX.2 klein 4B (simulated)".into(),
        role: Some("image".into()),
        variant_of: None,
        variant: None,
        summary: Some("Generates images quickly in four sampling steps.".into()),
        licence: Licence {
            name: "Apache-2.0".into(),
            url: Some("https://huggingface.co/black-forest-labs/FLUX.2-klein-4B".into()),
            commercial_use: CommercialUse::Allowed,
        },
        memory: MemoryNeed { vram_mb: 11_800, ram_mb: 40_000 },
        parked_ram_mb: 20_000,
        reduced_memory: None,
        needs: Vec::new(),
        // The size the real worker declares (workers/image/src/glaise_image/flux2.py).
        download_mb: Some(15_240),
        access_url: None,
    };
    vec![
        base.clone(),
        ModelDescriptor {
            id: "flux-2-klein-4b-nf4".into(),
            title: "FLUX.2 klein 4B NF4 (simulated)".into(),
            variant_of: Some(image::MODEL.into()),
            variant: Some("nf4".into()),
            summary: Some("Quantizes the base weights at load time to fit smaller GPUs.".into()),
            memory: MemoryNeed { vram_mb: 3_050, ram_mb: 6_000 },
            parked_ram_mb: 5_000,
            download_mb: Some(0),
            ..base.clone()
        },
        ModelDescriptor {
            id: "flux-2-klein-4b-q8_0-fp8".into(),
            title: "FLUX.2 klein 4B Q8_0 + FP8 (simulated)".into(),
            variant_of: Some(image::MODEL.into()),
            variant: Some("q8_0-fp8".into()),
            summary: Some("Q8_0 transformer and FP8 text encoder.".into()),
            // The figures the real worker declares (workers/image/src/glaise_image/flux2.py).
            memory: MemoryNeed { vram_mb: 11_700, ram_mb: 9_900 },
            parked_ram_mb: 11_800,
            reduced_memory: Some(MemoryNeed { vram_mb: 5_500, ram_mb: 11_800 }),
            download_mb: Some(9_226),
            ..base.clone()
        },
        ModelDescriptor {
            id: "flux-3-klein".into(),
            title: "FLUX 3 Klein (simulated)".into(),
            summary: Some("Draws clean areas of colour that give sharper 3D textures.".into()),
            licence: Licence {
                name: "FLUX Kommunity License v1.0".into(),
                url: Some("https://huggingface.co/black-forest-labs/flux-3-image-klein".into()),
                commercial_use: CommercialUse::Conditional,
            },
            memory: MemoryNeed { vram_mb: 13_400, ram_mb: 40_000 },
            download_mb: Some(37_683),
            access_url: Some("https://huggingface.co/black-forest-labs/flux-3-image-klein".into()),
            ..base.clone()
        },
        ModelDescriptor {
            id: "flux-3-klein-int8".into(),
            title: "FLUX 3 Klein INT8 (simulated)".into(),
            variant_of: Some("flux-3-klein".into()),
            variant: Some("int8".into()),
            summary: Some(
                "INT8 transformer and encoder, without prompt rewriting: for 8 GB cards.".into(),
            ),
            licence: Licence {
                name: "FLUX Kommunity License v1.0".into(),
                url: Some(
                    "https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy".into(),
                ),
                commercial_use: CommercialUse::Conditional,
            },
            memory: MemoryNeed { vram_mb: 7_500, ram_mb: 17_000 },
            parked_ram_mb: 12_500,
            reduced_memory: Some(MemoryNeed { vram_mb: 4_000, ram_mb: 17_000 }),
            download_mb: Some(10_524),
            access_url: Some(
                "https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy".into(),
            ),
            ..base.clone()
        },
        ModelDescriptor {
            id: "flux-3-klein-int8-pup".into(),
            title: "FLUX 3 Klein INT8 with upsampler (simulated)".into(),
            variant_of: Some("flux-3-klein".into()),
            variant: Some("int8-pup".into()),
            summary: Some(
                "INT8 transformer, encoder and prompt upsampler: rewrites prompts like the original."
                    .into(),
            ),
            licence: Licence {
                name: "FLUX Kommunity License v1.0".into(),
                url: Some(
                    "https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy".into(),
                ),
                commercial_use: CommercialUse::Conditional,
            },
            // The figures the real worker declares (workers/image/src/glaise_image/flux3.py).
            memory: MemoryNeed { vram_mb: 11_400, ram_mb: 27_000 },
            parked_ram_mb: 26_500,
            reduced_memory: Some(MemoryNeed { vram_mb: 7_000, ram_mb: 27_000 }),
            download_mb: Some(19_840),
            access_url: Some(
                "https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy".into(),
            ),
            ..base.clone()
        },
        ModelDescriptor {
            id: "qwen-image-2.1-turbo".into(),
            title: "Qwen-Image 2.1 Turbo (simulated)".into(),
            summary: Some("Follows prompts closely with an illustrated look.".into()),
            licence: Licence {
                name: "Qwen Research License".into(),
                url: Some("https://huggingface.co/Qwen/Qwen-Image-2.1-Turbo".into()),
                commercial_use: CommercialUse::Forbidden,
            },
            memory: MemoryNeed { vram_mb: 24_000, ram_mb: 40_000 },
            parked_ram_mb: 31_000,
            download_mb: Some(30_925),
            ..base
        },
    ]
}

fn shape_models() -> Vec<ModelDescriptor> {
    let base = ModelDescriptor {
        id: shape::MODEL.into(),
        title: "TRELLIS.2-4B (simulated)".into(),
        role: Some("shape".into()),
        variant_of: None,
        variant: None,
        summary: Some("Builds 3D geometry and PBR textures from one image.".into()),
        // As the real worker declares it: TRELLIS.2 is MIT, but it reads the picture through
        // DINOv3, whose licence puts conditions on commercial use. The demo must not promise
        // more than the real model allows.
        licence: Licence {
            name: "MIT, with DINOv3 under the DINOv3 License".into(),
            url: Some("https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m".into()),
            commercial_use: CommercialUse::Conditional,
        },
        memory: MemoryNeed { vram_mb: 11_400, ram_mb: 23_800 },
        parked_ram_mb: 21_000,
        reduced_memory: None,
        // Like the real model, a 1536 grid needs more than the others.
        needs: vec![ParamNeed {
            param: "resolution".into(),
            at_least: 1536.0,
            memory: MemoryNeed { vram_mb: 15_500, ram_mb: 23_800 },
            reduced_memory: None,
        }],
        download_mb: Some(15_667),
        access_url: None,
    };
    vec![
        base.clone(),
        ModelDescriptor {
            id: "trellis-2-4b-int8".into(),
            title: "TRELLIS.2-4B INT8 (simulated)".into(),
            variant_of: Some(shape::MODEL.into()),
            variant: Some("int8".into()),
            summary: Some("INT8 flows at 1024, for 8 GB of VRAM and 32 GB of RAM.".into()),
            memory: MemoryNeed { vram_mb: 11_400, ram_mb: 21_000 },
            parked_ram_mb: 12_500,
            reduced_memory: Some(MemoryNeed { vram_mb: 5_120, ram_mb: 21_000 }),
            download_mb: Some(8_260),
            ..base.clone()
        },
        ModelDescriptor {
            id: "pixal3d".into(),
            title: "Pixal3D (simulated)".into(),
            summary: Some("Projects the reference image into 3D to align the front view.".into()),
            licence: Licence {
                url: Some("https://huggingface.co/Comfy-Org/Pixal3D".into()),
                ..base.licence
            },
            memory: MemoryNeed { vram_mb: 15_600, ram_mb: 23_800 },
            download_mb: Some(12_595),
            ..base
        },
        rasteriser_model(
            shape::GLAISE_RASTERISER,
            "Glaise3D rasteriser",
            "The worker's own, written with PyTorch. Nothing to install.",
            Licence {
                name: "Apache-2.0".into(),
                url: Some("https://www.apache.org/licenses/LICENSE-2.0".into()),
                commercial_use: CommercialUse::Allowed,
            },
            None,
        ),
        // As the real worker declares it when it is not compiled into the image (ADR 0057): a
        // wheel of 17 MiB, downloaded from the Models window once its licence is accepted.
        rasteriser_model(
            shape::NVDIFFRAST,
            "nvdiffrast",
            "NVIDIA's rasteriser, the one TRELLIS.2 was written with. For research and \
             evaluation only: what is exported with it may not be used commercially.",
            Licence {
                name: "NVIDIA Source Code License (non-commercial)".into(),
                url: Some("https://github.com/NVlabs/nvdiffrast/blob/main/LICENSE.txt".into()),
                commercial_use: CommercialUse::Forbidden,
            },
            Some(17),
        ),
        repaint_model(),
        mv_adapter_model(),
        head_model(),
        projection_model(),
    ]
}

/// The projection of the picture onto a finished model, as the real shape worker declares it
/// (ADR 0060): code, with the memory it uses, nothing to download.
fn projection_model() -> ModelDescriptor {
    ModelDescriptor {
        id: project::MODEL.into(),
        title: "Glaise3D picture projection".into(),
        role: Some("projection".into()),
        variant_of: None,
        variant: None,
        summary: Some(
            "Projects the source picture onto a finished model, where the picture sees it. \
             Nothing to install."
                .into(),
        ),
        licence: Licence {
            name: "Apache-2.0".into(),
            url: Some("https://www.apache.org/licenses/LICENSE-2.0".into()),
            commercial_use: CommercialUse::Allowed,
        },
        memory: MemoryNeed { vram_mb: 4_096, ram_mb: 9_000 },
        parked_ram_mb: 0,
        reduced_memory: None,
        needs: Vec::new(),
        download_mb: None,
        access_url: None,
    }
}

/// The cut of a head and the projection of its redrawn picture, as the real shape worker
/// declares them (ADR 0055): code, with the memory it was measured to use, nothing to download.
fn head_model() -> ModelDescriptor {
    ModelDescriptor {
        id: head::MODEL.into(),
        title: "Glaise3D head projection".into(),
        role: Some("head".into()),
        variant_of: None,
        variant: None,
        summary: Some(
            "Cuts the head of a character, draws it alone, and lays its redrawn picture back \
             onto it, the eyelids smoothed where the YuNet face detector finds the eyes. \
             Nothing to install."
                .into(),
        ),
        licence: Licence {
            name: "Apache-2.0, with the YuNet face detector under MIT".into(),
            url: Some("https://www.apache.org/licenses/LICENSE-2.0".into()),
            commercial_use: CommercialUse::Allowed,
        },
        memory: MemoryNeed { vram_mb: 1_024, ram_mb: 6_000 },
        parked_ram_mb: 0,
        reduced_memory: None,
        needs: Vec::new(),
        download_mb: None,
        access_url: None,
    }
}

fn rasteriser_model(
    id: &str,
    title: &str,
    summary: &str,
    licence: Licence,
    download_mb: Option<u32>,
) -> ModelDescriptor {
    ModelDescriptor {
        id: id.into(),
        title: title.into(),
        role: Some("rasteriser".into()),
        variant_of: None,
        variant: None,
        summary: Some(summary.into()),
        licence,
        memory: MemoryNeed { vram_mb: 0, ram_mb: 0 },
        parked_ram_mb: 0,
        reduced_memory: None,
        needs: Vec::new(),
        download_mb,
        access_url: None,
    }
}

fn judge_models() -> Vec<ModelDescriptor> {
    let base = ModelDescriptor {
        id: review::MODEL.into(),
        title: "Qwen3.5 9B (simulated)".into(),
        role: Some("judge".into()),
        variant_of: None,
        variant: None,
        summary: Some("Gives a quick review of an image or a 3D model.".into()),
        // The licences and sizes the real worker declares (workers/judge/src/glaise_judge/): the
        // GGUF files are quantized copies of the original weights and keep their licence.
        licence: judge_licence("https://huggingface.co/Qwen/Qwen3.5-9B"),
        memory: MemoryNeed { vram_mb: 10_300, ram_mb: 2_300 },
        parked_ram_mb: 0,
        reduced_memory: None,
        needs: Vec::new(),
        download_mb: Some(9_962),
        access_url: None,
    };
    vec![
        base.clone(),
        ModelDescriptor {
            id: "gemma-4-12b".into(),
            title: "Gemma 4 12B (simulated)".into(),
            summary: Some("Offers a second opinion from a different model family.".into()),
            licence: judge_licence("https://huggingface.co/google/gemma-4-12B-it"),
            memory: MemoryNeed { vram_mb: 13_000, ram_mb: 3_000 },
            download_mb: Some(12_250),
            ..base.clone()
        },
        ModelDescriptor {
            id: "qwen3.8-27b".into(),
            title: "Qwen3.8 27B (simulated)".into(),
            summary: Some("Pays closer attention to small defects in a review.".into()),
            licence: judge_licence("https://huggingface.co/Qwen/Qwen3.8-27B"),
            memory: MemoryNeed { vram_mb: 20_480, ram_mb: 4_000 },
            download_mb: Some(19_835),
            ..base
        },
    ]
}

/// The three judges are published under Apache-2.0, each on its own page.
fn judge_licence(url: &str) -> Licence {
    Licence {
        name: "Apache-2.0".into(),
        url: Some(url.into()),
        commercial_use: CommercialUse::Allowed,
    }
}

fn rig_models() -> Vec<ModelDescriptor> {
    let base = ModelDescriptor {
        id: rig::MODEL.into(),
        title: "SkinTokens (simulated)".into(),
        role: Some("rig".into()),
        variant_of: None,
        variant: None,
        summary: Some("Generates a skeleton and skin weights for a 3D model.".into()),
        licence: Licence {
            name: "MIT (with Qwen3-0.6B, Apache-2.0)".into(),
            url: Some("https://github.com/VAST-AI-Research/SkinTokens".into()),
            commercial_use: CommercialUse::Allowed,
        },
        memory: MemoryNeed { vram_mb: 9_000, ram_mb: 12_000 },
        parked_ram_mb: 0,
        reduced_memory: None,
        needs: Vec::new(),
        download_mb: Some(1_536),
        access_url: None,
    };
    vec![
        base.clone(),
        ModelDescriptor {
            id: "unirig".into(),
            title: "UniRig (simulated)".into(),
            summary: Some("Offers an alternative skeleton and skin weights.".into()),
            licence: Licence {
                name: "MIT".into(),
                url: Some("https://github.com/VAST-AI-Research/UniRig".into()),
                commercial_use: CommercialUse::Allowed,
            },
            memory: MemoryNeed { vram_mb: 8_000, ram_mb: 12_000 },
            download_mb: Some(5_530),
            ..base
        },
    ]
}

/// UltraTex, as the real shape worker declares it (ADR 0049): a pair of LoRAs on FLUX.2 klein
/// base 9B, so the licence of FLUX.2 klein forbids commercial use.
fn repaint_model() -> ModelDescriptor {
    ModelDescriptor {
        id: repaint::MODEL.into(),
        title: "UltraTex (simulated)".into(),
        role: Some("repaint".into()),
        variant_of: None,
        variant: None,
        summary: Some(
            "Paints a finished model again from its picture, on every side. Built on FLUX.2 klein base 9B, whose licence forbids commercial use."
                .into(),
        ),
        licence: Licence {
            name: "FLUX Non-Commercial License, with UltraTex under MIT".into(),
            url: Some(
                "https://huggingface.co/black-forest-labs/FLUX.2-klein-9B/blob/main/LICENSE.md"
                    .into(),
            ),
            commercial_use: CommercialUse::Forbidden,
        },
        memory: MemoryNeed { vram_mb: 13_500, ram_mb: 16_000 },
        parked_ram_mb: 14_000,
        reduced_memory: None,
        // Like the real painter, larger views need more.
        needs: vec![
            view_size_need(1536.0, MemoryNeed { vram_mb: 18_500, ram_mb: 16_000 }),
            view_size_need(2048.0, MemoryNeed { vram_mb: 25_000, ram_mb: 16_000 }),
        ],
        download_mb: Some(12_124),
        access_url: None,
    }
}

/// What a repaint needs from a side of its painted views up.
fn view_size_need(at_least: f64, memory: MemoryNeed) -> ParamNeed {
    ParamNeed { param: "view_size".into(), at_least, memory, reduced_memory: None }
}

fn mv_adapter_model() -> ModelDescriptor {
    ModelDescriptor {
        id: repaint::MV_ADAPTER.into(),
        title: "MV-Adapter (simulated)".into(),
        role: Some("repaint".into()),
        variant_of: None,
        variant: None,
        summary: Some(
            "Paints a finished model again from its picture, on every side, colours only. Built on \
             Stable Diffusion XL; commercial use is allowed within its licence's use restrictions."
                .into(),
        ),
        licence: Licence {
            name: "CreativeML Open RAIL++-M (SDXL), with MV-Adapter under Apache-2.0".into(),
            url: Some(
                "https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/blob/main/LICENSE.md"
                    .into(),
            ),
            commercial_use: CommercialUse::Conditional,
        },
        memory: MemoryNeed { vram_mb: 14_000, ram_mb: 17_000 },
        parked_ram_mb: 9_500,
        reduced_memory: None,
        needs: vec![view_size_need(1024.0, MemoryNeed { vram_mb: 20_500, ram_mb: 17_000 })],
        download_mb: Some(10_215),
        access_url: None,
    }
}

fn animation_model() -> ModelDescriptor {
    ModelDescriptor {
        id: animation::MODEL.into(),
        title: "UniMate (simulated)".into(),
        role: Some("animation".into()),
        variant_of: None,
        variant: None,
        summary: Some("Generates a motion clip for a rig from a text prompt.".into()),
        licence: Licence {
            name: "CC BY-NC 4.0".into(),
            url: Some("https://creativecommons.org/licenses/by-nc/4.0/".into()),
            commercial_use: CommercialUse::Forbidden,
        },
        memory: MemoryNeed { vram_mb: 8_000, ram_mb: 12_000 },
        parked_ram_mb: 0,
        reduced_memory: None,
        needs: Vec::new(),
        download_mb: Some(3_000),
        access_url: None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn model(kind: ProfileKind, id: &str) -> ModelDescriptor {
        Profile::new(kind).model(Some(id)).cloned().expect("the demo declares this model")
    }

    #[test]
    fn judges_show_the_licence_and_size_of_their_own_weights() {
        let pages = [
            ("qwen3.5-9b", "https://huggingface.co/Qwen/Qwen3.5-9B", 9_962),
            ("gemma-4-12b", "https://huggingface.co/google/gemma-4-12B-it", 12_250),
            ("qwen3.8-27b", "https://huggingface.co/Qwen/Qwen3.8-27B", 19_835),
        ];
        for (id, page, download_mb) in pages {
            let judge = model(ProfileKind::Judge, id);
            assert_eq!(judge.download_mb, Some(download_mb), "{id}");
            let licence = judge.licence;
            assert_eq!(licence.name, "Apache-2.0", "{id}");
            assert_eq!(licence.url.as_deref(), Some(page), "{id}");
            assert_eq!(licence.commercial_use, CommercialUse::Allowed, "{id}");
        }
    }

    #[test]
    fn flux2_klein_downloads_what_the_real_worker_declares() {
        assert_eq!(model(ProfileKind::Image, "flux-2-klein-4b").download_mb, Some(15_240));
    }

    #[test]
    fn the_repaint_offers_its_painters_and_the_shape_tasks_their_engines() {
        let manifest = Profile::new(ProfileKind::Shape).manifest;
        for task in &manifest.tasks {
            if matches!(task.model.as_deref(), None | Some(head::MODEL | project::MODEL)) {
                continue; // no model or one model, nothing to choose
            }
            let choices: &[_] = if task.name == repaint::TASK {
                &[repaint::MODEL, repaint::MV_ADAPTER]
            } else {
                &[shape::MODEL, "trellis-2-4b-int8", "pixal3d"]
            };
            assert_eq!(task.models, choices, "{}", task.name);
            assert_eq!(task.model.as_deref(), Some(choices[0]));
            let schema = &task.params_schema["properties"]["model"];
            assert_eq!(schema["enum"], json!(choices));
            assert_eq!(schema["default"], choices[0]);
        }
        let painters: Vec<_> = manifest
            .models
            .iter()
            .filter(|model| model.role.as_deref() == Some("repaint"))
            .map(|model| model.id.as_str())
            .collect();
        assert_eq!(painters, [repaint::MODEL, repaint::MV_ADAPTER]);
        let adapter = model(ProfileKind::Shape, repaint::MV_ADAPTER);
        assert_eq!(adapter.licence.commercial_use, CommercialUse::Conditional);
        // Each larger side of the painted views is planned with figures of its own.
        for (painter, sides) in
            [(repaint::MODEL, &[1536.0, 2048.0][..]), (repaint::MV_ADAPTER, &[1024.0])]
        {
            let needs = model(ProfileKind::Shape, painter).needs;
            assert!(needs.iter().all(|need| need.param == "view_size"), "{painter}");
            let thresholds: Vec<_> = needs.iter().map(|need| need.at_least).collect();
            assert_eq!(thresholds, sides, "{painter}");
        }
        assert_eq!(adapter.download_mb, Some(10_215));
    }

    #[test]
    fn every_demo_licence_points_to_a_page() {
        for kind in [
            ProfileKind::Image,
            ProfileKind::Shape,
            ProfileKind::Judge,
            ProfileKind::Rig,
            ProfileKind::Animation,
        ] {
            for model in Profile::new(kind).manifest.models {
                assert!(model.licence.url.is_some(), "{} has no licence page", model.id);
                assert!(!model.licence.name.contains("Unreviewed"), "{}", model.id);
            }
        }
    }
}
