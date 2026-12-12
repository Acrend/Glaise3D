"""FLUX.2 klein 4B and its quantized transformers."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from glaise_worker import Licence, Model, torch_memory
from glaise_worker.weights import Repo

from . import fp8, weights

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

# Measured on 2026-12-10 on an RTX 5090, 1024 x 1024, 4 steps, six pictures, in the worker
# process: on the GPU, 7902 MiB of VRAM at the peak and 1.2 s per picture; taking turns,
# 3040 MiB and 2.2 s. RAM peaked at 8.9 GB either way (the quantization runs on the GPU), and
# 7.1 to 8.5 GB stayed parked. Figures rounded up by about 10%.
NF4 = replace(
    BASE,
    id=f"{BASE.id}-nf4",
    title=f"{BASE.title} NF4",
    vram_mb=8700,
    ram_mb=9800,
    parked_ram_mb=9000,
    reduced_vram_mb=3400,
    reduced_ram_mb=9800,
    variant_of=BASE.id,
    variant="nf4",
    summary="Quantizes the transformer and text encoder from the original weights on load.",
)


@dataclass(frozen=True)
class Memory:
    """What a version takes with every component on the GPU, rounded up by about 10%."""

    vram_mb: int
    ram_mb: int
    parked_ram_mb: int
    reduced_vram_mb: int | None = None
    reduced_ram_mb: int | None = None


def _file_variant(variant: str, checkpoint: Repo, download_mb: int, memory: Memory) -> Model:
    return replace(
        BASE,
        id=f"{BASE.id}-{variant}",
        title=f"{BASE.title} {variant.upper()}",
        vram_mb=memory.vram_mb,
        ram_mb=memory.ram_mb,
        parked_ram_mb=memory.parked_ram_mb,
        reduced_vram_mb=8500,
        reduced_ram_mb=21000,
        download_mb=download_mb,
        repos=(weights.without_transformer_weights(weights.REPO), checkpoint),
        variant_of=BASE.id,
        variant=variant,
        summary=f"{variant.upper()} transformer with the original BF16 text encoder.",
    )


# Measured on 2026-12-10 on an RTX 5090, 1024 x 1024, six pictures, in the worker process. On the
# GPU: Q8_0 14784 MiB of VRAM at the peak, 9.9 GB of RAM, 1.2 s per picture; Q4_K_M 13184 MiB,
# 8.3 GB, 1.3 s. Taking turns (the reduced figures, measured on 2026-12-06 and again on
# 2026-12-10): 7952 MiB for both, the BF16 text encoder alone, 14.4 to 17.5 GB of RAM, 4.2 to
# 5.5 s per picture. Parked: 14.1 to 15.9 GB for Q8_0, 12.5 to 14.1 GB for Q4_K_M.
# The text encoder in FP8 (`fp8.py`), from unsloth's repository of FLUX.2 klein 4B quantised
# files (Apache-2.0, as the original). Pinned: the loader knows this file's layout only.
FP8_ENCODER = Repo(
    "unsloth/FLUX.2-klein-4B-FP8",
    files=("FLUX.2-klein-4B-text_encoder-FP8.safetensors",),
    revision="781a4a598429cde0d0478abff885237f6d11096b",
)
# Only the configurations of the original's transformer and encoder, none of their weights.
CONFIG = replace(
    weights.REPO,
    folders=("scheduler/", "tokenizer/", "vae/"),
    files=(
        "model_index.json",
        "transformer/config.json",
        "text_encoder/config.json",
        "text_encoder/generation_config.json",
    ),
)


def _light_variant(variant: str, checkpoint: Repo, download_mb: int, memory: Memory) -> Model:
    """A GGUF transformer and the FP8 encoder: what neither the original nor a GGUF file shrinks."""
    return replace(
        _file_variant(variant, checkpoint, download_mb, memory),
        id=f"{BASE.id}-{variant}-fp8",
        title=f"{BASE.title} {variant.upper()} + FP8",
        reduced_vram_mb=memory.reduced_vram_mb,
        reduced_ram_mb=memory.reduced_ram_mb,
        repos=(CONFIG, checkpoint, FP8_ENCODER),
        variant=f"{variant}-fp8",
        summary=f"{variant.upper()} transformer and FP8 text encoder.",
    )


MODELS = (
    BASE,
    NF4,
    # The NVFP4 file (black-forest-labs/FLUX.2-klein-4b-nvfp4) was tried on 2026-12-06: it loads
    # and runs, and every picture is noise. Not offered until its layers are read as intended.
    _file_variant(
        "q8_0",
        weights.gguf_repo("unsloth/FLUX.2-klein-4B-GGUF", BASE.id, "Q8_0"),
        11950,
        Memory(vram_mb=16300, ram_mb=11000, parked_ram_mb=16500),
    ),
    _file_variant(
        "q4_k_m",
        weights.gguf_repo("unsloth/FLUX.2-klein-4B-GGUF", BASE.id, "Q4_K_M"),
        10329,
        Memory(vram_mb=14500, ram_mb=9500, parked_ram_mb=14800),
    ),
    # Measured on 2026-12-10 on an RTX 5090, 1024 x 1024, six pictures, in the worker process.
    # Whole: 10624 MiB of VRAM at the peak, 9.0 GB of RAM, 1.25 s per picture. Taking turns under
    # a budget of 7000 MiB (an 8 GB card): 4974 MiB, 10.7 GB of RAM, 3.7 s. Parked: 9.9 to 10.7
    # GB. Q4_K_M with the same encoder was measured too (9.0 GB whole, 3.7 GB taking turns,
    # 2.9 s) and is not offered: its pictures drift further from the original's, and it would
    # not go whole on a 12 GB card either.
    _light_variant(
        "q8_0",
        weights.gguf_repo("unsloth/FLUX.2-klein-4B-GGUF", BASE.id, "Q8_0"),
        9226,
        Memory(
            vram_mb=11700,
            ram_mb=9900,
            parked_ram_mb=11800,
            reduced_vram_mb=5500,
            reduced_ram_mb=11800,
        ),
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


def open_file_variant(path: Path, checkpoint: Path, encoder: Path | None = None) -> Any:
    """The pipeline with the transformer of `checkpoint`, and the FP8 encoder of `encoder`."""
    import torch
    from diffusers import Flux2KleinPipeline, Flux2Transformer2DModel

    transformer = weights.open_transformer(Flux2Transformer2DModel, path, checkpoint)
    components = {"transformer": transformer}
    if encoder is not None:
        components["text_encoder"] = fp8.qwen3_encoder(path / "text_encoder", encoder)
    return Flux2KleinPipeline.from_pretrained(
        path, **components, dtype=torch.bfloat16, local_files_only=True
    )
