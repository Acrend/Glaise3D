"""Qwen-Image 2.1 Turbo, with the checkpoint's eight-sigma schedule."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from glaise_worker import Licence, Model
from glaise_worker.weights import Repo

from . import weights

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


def _gguf_variant(variant: str, download_mb: int, vram_mb: int, ram_mb: int) -> Model:
    # Unmeasured. Use the same margins with VARIANTS' smaller transformer file.
    return replace(
        BASE,
        id=f"{BASE.id}-{variant.lower()}",
        title=f"{BASE.title} {variant}",
        vram_mb=vram_mb,
        ram_mb=ram_mb,
        parked_ram_mb=download_mb,
        reduced_ram_mb=ram_mb,
        download_mb=download_mb,
        repos=(
            weights.without_transformer_weights(REPO),
            weights.gguf_repo("unsloth/Qwen-Image-2.1-Turbo-GGUF", BASE.id, variant),
        ),
        variant_of=BASE.id,
        variant=variant.lower(),
        summary=f"{variant} transformer with the original BF16 vision-language encoder.",
    )


MODELS = (
    BASE,
    _gguf_variant("Q8_0", 24627, 30000, 32000),
    _gguf_variant("Q4_K_M", 21384, 27000, 29000),
)


def open_pipeline(path: Path, checkpoint: Path | None) -> Any:
    import torch
    from diffusers import DiffusionPipeline, QwenImage21Transformer2DModel

    components = {}
    if checkpoint is not None:
        components["transformer"] = weights.open_transformer(
            QwenImage21Transformer2DModel, path, checkpoint
        )
    return DiffusionPipeline.from_pretrained(
        path, dtype=torch.bfloat16, local_files_only=True, **components
    )
