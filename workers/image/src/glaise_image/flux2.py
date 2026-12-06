"""FLUX.2 klein 4B and its quantized transformers."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from glaise_worker import Licence, Model, torch_memory
from glaise_worker.weights import Repo

from . import weights

STEPS = 4
GUIDANCE = 1.0  # distillation removes the need for classifier-free guidance

# Measured on 2026-12-05 on an RTX 5090, 1024x1024, 4 steps, weights on disk, rounded up
# by about 10%. Cold load and run: 18082 MiB reserved VRAM, 9500 MiB peak process RAM.
# Parked: 17280 MiB of process RAM, including about 2000 MiB for PyTorch and CUDA.
# Sequential offload under a 6700 MiB budget: 2508 MiB VRAM, 17.3 GB of RAM and 5 s per
# image, versus 3 s fully on GPU. Model offload: 8232 MiB VRAM, 20.0 GB of RAM, about 7 s
# (scripts/gpu-memory-tiers.sh). Download size counts the Diffusers layout in the prototype cache.
BASE = Model(
    id="flux-2-klein-4b",
    title="FLUX.2 klein 4B",
    licence=Licence(
        name="Apache-2.0",
        commercial_use="allowed",
        url=f"https://huggingface.co/{weights.REPO.id}",
    ),
    vram_mb=20000,
    ram_mb=10500,
    parked_ram_mb=17000,
    reduced_vram_mb=3200,
    reduced_ram_mb=21000,
    download_mb=15240,
    repos=(weights.REPO,),
    role="image",
    summary="Fast four-step generation and editing.",
)

# Prototype REFERENCE: 2.97 GiB typical allocated VRAM, 4.88 GiB maximum and 2.3 s warm,
# at 1024 square under a 6 GiB cap. Full GPU placement exceeded the cap at VAE decode.
# RAM was not measured. Allow the same cold-load RAM as the prototype BF16 offload path,
# with about 6 GiB parked for the quantized weights, unquantized layers and VAE.
NF4 = replace(
    BASE,
    id=f"{BASE.id}-nf4",
    title=f"{BASE.title} NF4",
    vram_mb=6000,
    ram_mb=21000,
    parked_ram_mb=6500,
    reduced_vram_mb=None,
    reduced_ram_mb=None,
    variant_of=BASE.id,
    variant="nf4",
    summary="Quantizes the transformer and text encoder from the original weights on load.",
)


def _file_variant(variant: str, checkpoint: Repo, download_mb: int) -> Model:
    # No prototype memory measurements for these files. The unchanged BF16 encoder
    # dominates model offload; use the measured BF16 offload peak with room for decoding.
    # Estimate parked RAM from the selected weights and cold-load RAM from the BF16 path.
    return replace(
        BASE,
        id=f"{BASE.id}-{variant}",
        title=f"{BASE.title} {variant.upper()}",
        vram_mb=9500,
        ram_mb=21000,
        parked_ram_mb=download_mb,
        reduced_vram_mb=None,
        reduced_ram_mb=None,
        download_mb=download_mb,
        repos=(weights.without_transformer_weights(weights.REPO), checkpoint),
        variant_of=BASE.id,
        variant=variant,
        summary=f"{variant.upper()} transformer with the original BF16 text encoder.",
    )


MODELS = (
    BASE,
    NF4,
    _file_variant(
        "nvfp4",
        Repo(
            "black-forest-labs/FLUX.2-klein-4b-nvfp4", files=("flux-2-klein-4b-nvfp4.safetensors",)
        ),
        10195,
    ),
    _file_variant(
        "q8_0", weights.gguf_repo("unsloth/FLUX.2-klein-4B-GGUF", BASE.id, "Q8_0"), 11950
    ),
    _file_variant(
        "q4_k_m", weights.gguf_repo("unsloth/FLUX.2-klein-4B-GGUF", BASE.id, "Q4_K_M"), 10329
    ),
)


def open_pipeline(path: Path) -> Any:
    import torch
    from diffusers import Flux2KleinPipeline

    return Flux2KleinPipeline.from_pretrained(path, dtype=torch.bfloat16)


def open_nf4(path: Path, vram_budget_mb: int | None) -> Any:
    """Quantize the original transformer and text encoder. The VAE stays in BF16."""
    import torch
    from diffusers import DiffusionPipeline, PipelineQuantizationConfig

    torch_memory.cap_vram(vram_budget_mb)
    config = PipelineQuantizationConfig(
        quant_backend="bitsandbytes_4bit",
        quant_kwargs={
            "load_in_4bit": True,
            "bnb_4bit_quant_type": "nf4",
            "bnb_4bit_compute_dtype": torch.bfloat16,
        },
        components_to_quantize=["transformer", "text_encoder"],
    )
    return DiffusionPipeline.from_pretrained(
        path, quantization_config=config, dtype=torch.bfloat16, local_files_only=True
    )


def open_file_variant(path: Path, checkpoint: Path) -> Any:
    import torch
    from diffusers import Flux2KleinPipeline, Flux2Transformer2DModel

    transformer = weights.open_transformer(Flux2Transformer2DModel, path, checkpoint)
    return Flux2KleinPipeline.from_pretrained(
        path, transformer=transformer, dtype=torch.bfloat16, local_files_only=True
    )
