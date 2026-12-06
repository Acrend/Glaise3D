"""Qwen-Image 2.1 Turbo, with the checkpoint's eight-sigma schedule."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from glaise_worker import Licence, Model
from glaise_worker.weights import Repo

STEPS = 8
GUIDANCE = 1.0  # QwenImage21Pipeline calls this true_cfg_scale

REPO = Repo(
    "Qwen/Qwen-Image-2.1-Turbo",
    folders=("processor/", "scheduler/", "text_encoder/", "transformer/", "vae/"),
    files=("model_index.json",),
)

# No prototype RAM or VRAM measurement. Estimate from VARIANTS' 14.2 GB transformer,
# 17.5 GB encoder, the cached VAE, and the prototype's 5 GiB activation margin.
# Under model offload the encoder is the largest component for all three versions.
BASE = Model(
    id="qwen-image-2.1-turbo",
    title="Qwen-Image 2.1 Turbo",
    licence=Licence(
        name="Qwen Research License",
        commercial_use="forbidden",
        url=f"https://huggingface.co/{REPO.id}/blob/main/LICENSE",
    ),
    vram_mb=37000,
    ram_mb=38000,
    parked_ram_mb=31000,
    reduced_vram_mb=22500,
    reduced_ram_mb=38000,
    download_mb=30949,
    repos=(REPO,),
    role="image",
    summary="Eight-step text-to-image generation.",
)


# GGUF versions (unsloth/Qwen-Image-2.1-Turbo-GGUF, Q8_0 and Q4_K_M) were tried on a GPU on
# 2026-12-06 and removed: both fail with "The size of tensor a (4096) must match the size of
# tensor b (8192) at non-singleton dimension 2".
MODELS = (BASE,)


def open_pipeline(path: Path) -> Any:
    import torch
    from diffusers import DiffusionPipeline

    return DiffusionPipeline.from_pretrained(path, dtype=torch.bfloat16, local_files_only=True)
