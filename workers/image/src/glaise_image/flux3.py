"""FLUX 3 Klein, including the prompt upsampler required by its modular pipeline."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from glaise_worker import Licence, Model
from glaise_worker.weights import Repo

from . import weights

STEPS = 16
STAGES = ("prompt_upsampler", "text_encoder", "transformer", "vae")
PUP_COMPONENTS = ("prompt_upsampler", "prompt_upsampler_processor")
PRETRAINED_COMPONENTS = (*STAGES, "tokenizer", "prompt_upsampler_processor")

REPO = Repo(
    "black-forest-labs/flux-3-image-klein",
    folders=("text_encoder/", "transformer/", "vae/"),
    files=("modular_model_index.json",),
    access_url="https://huggingface.co/black-forest-labs/flux-3-image-klein",
)
PUP = Repo(
    "black-forest-labs/flux-3-image-klein-pup",
    files=(
        "chat_template.jinja",
        "config.json",
        "generation_config.json",
        "model.safetensors",
        "preprocessor_config.json",
        "processor_config.json",
        "tokenizer.json",
        "tokenizer_config.json",
        "video_preprocessor_config.json",
    ),
)

# Prototype REFERENCE: 17.89 GiB peak GPU allocation and 24.2 s, four runs at a 28 GiB
# budget with model offload. System RAM was not measured. Estimate from the Diffusers
# snapshot and the 18.8 GB prompt upsampler, with room for transient allocations.
BASE = Model(
    id="flux-3-klein",
    title="FLUX 3 Klein",
    licence=Licence(
        name="FLUX Kommunity License v1.0",
        commercial_use="conditional",
        url=f"https://huggingface.co/{REPO.id}/blob/main/LICENSE.md",
    ),
    vram_mb=20000,
    ram_mb=43000,
    parked_ram_mb=38000,
    download_mb=37347,
    repos=(REPO, PUP),
    role="image",
    summary="Sixteen-step generation and reference-image editing with prompt rewriting.",
)


def _file_variant(variant: str, checkpoint: Repo, download_mb: int) -> Model:
    config = weights.without_transformer_weights(REPO)
    if checkpoint.id == REPO.id:
        repos = (replace(config, files=(*config.files, *checkpoint.files)), PUP)
    else:
        repos = (config, PUP, checkpoint)
    # Unmeasured. The prompt upsampler is unchanged and still sets the offload VRAM peak.
    # Estimate RAM from the selected weights and leave the same headroom as BF16.
    return replace(
        BASE,
        id=f"{BASE.id}-{variant}",
        title=f"{BASE.title} {variant.upper()}",
        ram_mb=download_mb + 6000,
        parked_ram_mb=download_mb + 1000,  # the VAE is loaded in FP32
        download_mb=download_mb,
        repos=repos,
        variant_of=BASE.id,
        variant=variant,
        summary=f"{variant.upper()} transformer with the original prompt upsampler and encoder.",
    )


MODELS = (
    BASE,
    _file_variant("nvfp4", Repo(REPO.id, files=("variants/nvfp4/model.safetensors",)), 31800),
    _file_variant("fp8r", Repo(REPO.id, files=("variants/fp8r/model.safetensors",)), 32744),
    _file_variant(
        "q8_0",
        weights.gguf_repo("unsloth/flux-3-image-klein-GGUF", "flux-3-image-klein", "Q8_0"),
        32573,
    ),
    _file_variant(
        "q4_k_m",
        weights.gguf_repo("unsloth/flux-3-image-klein-GGUF", "flux-3-image-klein", "Q4_K_M"),
        30265,
    ),
)


def checkpoint_path(model: Model, paths: list[Path]) -> Path | None:
    if model.variant is None:
        return None
    if len(paths) == 3:
        return paths[2] / model.repos[2].files[0]  # the GGUF repo follows the prompt upsampler
    return paths[0] / f"variants/{model.variant}/model.safetensors"


def open_pipeline(path: Path, pup: Path, checkpoint: Path | None) -> ModularImagePipeline:
    import torch
    from diffusers import Flux3Transformer2DModel, ModularPipeline

    pipe = ModularPipeline.from_pretrained(str(path), local_files_only=True)
    components = list(PRETRAINED_COMPONENTS)
    if checkpoint is not None:
        components.remove("transformer")
        transformer = weights.open_transformer(Flux3Transformer2DModel, path, checkpoint)
        pipe.register_components(transformer=transformer)
    # The modular index points at two repositories by name. Use the exact local snapshots
    # selected by the SDK, including when a quantized file supplies the transformer.
    pipe.load_components(
        names=components,
        pretrained_model_name_or_path={
            **dict.fromkeys(PUP_COMPONENTS, str(pup)),
            "default": str(path),
        },
        dtype={"vae": torch.float32, "default": torch.bfloat16},
        local_files_only=True,
    )
    missing = [name for name in PRETRAINED_COMPONENTS if getattr(pipe, name, None) is None]
    if missing:
        raise RuntimeError(f"FLUX 3 could not load components: {', '.join(missing)}")
    return ModularImagePipeline(pipe)


class ModularImagePipeline:
    """Run the modular stages in turn, since together they exceed the prototype's 32 GiB."""

    def __init__(self, pipe: Any) -> None:
        self.pipe = pipe
        self.hooks: list[Any] = []

    def place(self) -> None:
        from accelerate import cpu_offload_with_hook

        previous = None
        for name in STAGES:
            _, previous = cpu_offload_with_hook(
                getattr(self.pipe, name), "cuda", prev_module_hook=previous
            )
            self.hooks.append(previous)

    def park(self) -> None:
        for hook in reversed(self.hooks):
            hook.offload()
            hook.remove()
        self.hooks.clear()

    def unload(self) -> None:
        try:
            self.park()
        finally:
            self.pipe.unload_components(list(PRETRAINED_COMPONENTS))

    def draw(self, on_step: Callable[[int], None], **inputs: Any) -> Any:
        # Modular blocks do not take a DiffusionPipeline step callback.
        step = 0

        def count_step(_module: Any, _args: Any) -> None:
            nonlocal step
            step += 1
            on_step(min(step, STEPS))

        handle = self.pipe.transformer.register_forward_pre_hook(count_step)
        try:
            return self.pipe(output="images", **inputs)[0]
        finally:
            handle.remove()
            for hook in reversed(self.hooks):
                hook.offload()
