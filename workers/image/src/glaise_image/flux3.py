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
# The INT8 version runs half as many steps, as the ComfyUI workflow that ran the same INT8 files
# on an 8 GB laptop (ADR 0035) does. Black Forest Labs' pipeline defaults to 16; on an RTX 5060
# Laptop 8 steps give a picture of the same subject and framing, with some details redrawn, in
# half the time.
INT8_STEPS = 8
STAGES = ("prompt_upsampler", "text_encoder", "transformer", "vae")
INT8_STAGES = STAGES[1:]  # the INT8 version encodes the prompt as written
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
    repos = (replace(config, files=(*config.files, *checkpoint.files)), PUP)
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


# The INT8 ConvRot files that Black Forest Labs publishes for ComfyUI (ADR 0035), read without
# ComfyUI. Only the configurations, the tokenizer and the VAE come from the diffusers repository:
# neither its BF16 weights nor the 18.8 GB prompt upsampler are downloaded.
COMFY = Repo(
    "black-forest-labs/flux-3-image-klein-comfy",
    files=(
        "diffusion_models/flux3-image-klein-int8-convrot.safetensors",
        "text_encoders/qwen3vl_4b_int8_convrot.safetensors",
    ),
    access_url="https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy",
)
INT8_CONFIG = replace(
    REPO,
    folders=("vae/",),
    files=(
        "modular_model_index.json",
        "transformer/config.json",
        *(
            f"text_encoder/{name}"
            for name in (
                "chat_template.json",
                "config.json",
                "generation_config.json",
                "merges.txt",
                "preprocessor_config.json",
                "tokenizer.json",
                "tokenizer_config.json",
                "video_preprocessor_config.json",
                "vocab.json",
            )
        ),
    ),
)

# For a card of 8 GB and a machine of 32 GB. The weights stay in INT8: 5.4 GiB of transformer,
# 4.5 GiB of encoder (its 0.7 GiB embedding table is rebuilt in BF16 once), 0.3 GiB of VAE read
# in FP32. The components take turns on the GPU; one that does not fit beside its margin keeps
# the rest of its layers in RAM and copies each to the GPU when it runs (`int8_convrot.stream`).
# Measured on an RTX 5060 Laptop with 8 GB (6 December 2026) with scripts/gpu-memory-tiers.sh,
# 1024 x 1024 pictures: the VRAM peak follows the budget (5060 MiB under 5800, 5462 under 6200);
# RAM peaked at 15767 and 16679 MiB under 6200. Under 5800 two pictures peaked at 22342 and
# 25413 MiB, which nothing explains yet (issue #30): the RAM figures follow the runs that agree
# with the sizes above. The 4000 MiB reduced VRAM is still an estimate.
INT8 = replace(
    BASE,
    id=f"{BASE.id}-int8",
    title=f"{BASE.title} INT8",
    vram_mb=7500,
    ram_mb=17000,
    parked_ram_mb=12500,
    reduced_vram_mb=4000,
    reduced_ram_mb=17000,
    download_mb=10524,
    repos=(INT8_CONFIG, COMFY),
    variant_of=BASE.id,
    variant="int8",
    summary="Eight-step INT8 transformer and encoder, without prompt rewriting: for 8 GB cards.",
)


# The prompt upsampler in INT8 ConvRot, from the same ComfyUI repository; only the configurations,
# the processor and the tokenizer of the upsampler's own repository (ADR 0065).
UPSAMPLER_FILE = "text_encoders/qwen3.5_9b_flux3_prompt_upsampler_int8_convrot.safetensors"
COMFY_WITH_UPSAMPLER = replace(COMFY, files=(*COMFY.files, UPSAMPLER_FILE))
PUP_CONFIG = replace(PUP, files=tuple(name for name in PUP.files if name != "model.safetensors"))

# INT8 with the prompt rewritten, as the original and Black Forest Labs' INT8 workflow for
# ComfyUI do, and with their 16 steps. The upsampler is the largest stage: about 8 GiB of INT8
# layers and 1.9 GiB of embedding table rebuilt in BF16. Measured on an RTX 5090 (10 December 2026),
# 1024 x 1024, six pictures: 10330 MiB of VRAM at the peak, 24.8 GB of RAM (parked too), 20 s
# per picture, of which 17 s to rewrite the prompt (the original: 18264 MiB, 39.7 GB, 15 s, 8 s).
# Under a budget of 7000 MiB the upsampler streams its layers from RAM: 6708 MiB, the same RAM,
# and 130 s per picture, 125 s of them to rewrite the prompt.
INT8_UPSAMPLED = replace(
    INT8,
    id=f"{BASE.id}-int8-pup",
    title=f"{BASE.title} INT8 with upsampler",
    vram_mb=11400,
    ram_mb=27000,
    parked_ram_mb=26500,
    reduced_vram_mb=7000,
    reduced_ram_mb=27000,
    download_mb=19840,
    repos=(INT8_CONFIG, COMFY_WITH_UPSAMPLER, PUP_CONFIG),
    variant="int8-pup",
    summary="INT8 transformer, encoder and prompt upsampler: rewrites prompts like the original.",
)


# GGUF versions (unsloth/flux-3-image-klein-GGUF, Q8_0 and Q4_K_M) were tried on a GPU on
# 2026-12-06 and removed: both fail with "expected mat1 and mat2 to have the same dtype, but
# got: unsigned char != c10::BFloat16", because the GGUF weights are not dequantised on the
# path of the modular pipeline.
MODELS = (
    BASE,
    _file_variant("nvfp4", Repo(REPO.id, files=("variants/nvfp4/model.safetensors",)), 31800),
    _file_variant("fp8r", Repo(REPO.id, files=("variants/fp8r/model.safetensors",)), 32744),
    INT8,
    INT8_UPSAMPLED,
)


def checkpoint_path(model: Model, paths: list[Path]) -> Path | None:
    if model.variant is None:
        return None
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


def open_int8_pipeline(path: Path, comfy: Path, pup: Path | None = None) -> ModularImagePipeline:
    """The INT8 version (ADR 0035). Without `pup`, the pipeline less its prompt upsampler; with
    the folder of the upsampler's configurations, its INT8 upsampler too (ADR 0065).
    """
    import torch
    from diffusers import Flux3DistilledAutoBlocks, Flux3DistilledModularPipeline

    from . import int8

    # The blocks the repository names, less the upsampler when there is none. `pipe.blocks` is a
    # copy: the step is removed before the pipeline is made.
    blocks = Flux3DistilledAutoBlocks()
    if pup is None:
        blocks.sub_blocks.pop("prompt_upsampler")
    pipe = Flux3DistilledModularPipeline(
        blocks=blocks, pretrained_model_name_or_path=str(path), local_files_only=True
    )
    pipe.register_components(
        transformer=int8.flux3_transformer(path / "transformer", comfy / COMFY.files[0]),
        text_encoder=int8.qwen3vl_encoder(path / "text_encoder", comfy / COMFY.files[1]),
    )
    names = {"tokenizer": str(path), "vae": str(path)}
    stages = INT8_STAGES
    if pup is not None:
        pipe.register_components(
            prompt_upsampler=int8.qwen35_upsampler(pup, comfy / UPSAMPLER_FILE)
        )
        names["prompt_upsampler_processor"] = str(pup)
        stages = STAGES
    pipe.load_components(
        names=list(names),
        pretrained_model_name_or_path={**names, "default": str(path)},
        dtype={"vae": torch.float32, "default": torch.bfloat16},
        local_files_only=True,
    )
    missing = [name for name in (*stages, *names) if getattr(pipe, name, None) is None]
    if missing:
        raise RuntimeError(f"FLUX 3 INT8 could not load components: {', '.join(missing)}")
    return ModularImagePipeline(pipe, stages)


class ModularImagePipeline:
    """Run the modular stages in turn, since together they exceed the prototype's 32 GiB."""

    def __init__(self, pipe: Any, stages: tuple[str, ...] = STAGES) -> None:
        self.pipe = pipe
        self.stages = stages
        self.hooks: list[Any] = []

    @property
    def rewrites_prompt(self) -> bool:
        return "prompt_upsampler" in self.stages

    def place(self, turn_vram_mb: int) -> None:
        """Give each stage its turn on the GPU, with `turn_vram_mb` for its weights.

        The weights stay in RAM (`glaise_worker.offload`): a stage's turn copies them to the GPU,
        and the end of its turn drops that copy. The INT8 layers of a stage that does not
        fit stay in RAM beyond that budget and are copied to the GPU as they run.
        """
        from glaise_worker import int8_convrot

        previous = None
        for name in self.stages:
            stage = getattr(self.pipe, name)
            plain = sum(p.numel() * p.element_size() for p in stage.parameters())
            int8_convrot.stream(stage, "cuda", turn_vram_mb * 1024 * 1024 - plain)
            previous = one_way_turns(stage, "cuda", previous)
            self.hooks.append(previous)

    def park(self) -> None:
        """Leave the GPU and take the turns apart: the next `place` installs them again."""
        for hook in reversed(self.hooks):
            hook.offload()
            hook.remove()
        self.hooks.clear()

    def unload(self) -> None:
        try:
            self.park()
        finally:
            loaded = [n for n in PRETRAINED_COMPONENTS if getattr(self.pipe, n, None) is not None]
            self.pipe.unload_components(loaded)

    def draw(
        self,
        on_step: Callable[[int], None],
        start: Any | None = None,
        strength: float = 1.0,
        **inputs: Any,
    ) -> Any:
        """Draw a picture. With `start`, begin from that picture noised to `strength` rather than
        from noise: below 1, its layout survives, and less of it is redrawn the lower it is.
        """
        if start is not None and strength < 1:
            inputs.update(self._start_from(start, strength, inputs))
        # Modular blocks do not take a DiffusionPipeline step callback.
        step = 0

        def count_step(_module: Any, _args: Any) -> None:
            nonlocal step
            step += 1
            on_step(min(step, inputs["num_inference_steps"]))

        handle = self.pipe.transformer.register_forward_pre_hook(count_step)
        try:
            return self.pipe(output="images", **inputs)[0]
        finally:
            handle.remove()
            for hook in reversed(self.hooks):
                hook.offload()

    def _start_from(self, start: Any, strength: float, inputs: dict[str, Any]) -> dict[str, Any]:
        """The latents and the noise levels of a drawing that begins from `start`.

        The schedule is the usual one (constant shift, as `Flux3SetTimestepsStep` makes it); its
        first steps, those noisier than `strength`, are skipped, and `start` is encoded as the
        reference pictures are (`Flux3VaeEncoderStep`) and noised to the first level kept.
        """
        import numpy as np
        import torch

        vae = self.pipe.vae
        shift = float(self.pipe.scheduler.config.get("shift", 1.0))
        sigmas, level = start_schedule(int(inputs["num_inference_steps"]), shift, strength)
        picture = start.convert("RGB").resize((inputs["width"], inputs["height"]))
        pixels = torch.from_numpy(np.asarray(picture, dtype=np.float32) / 127.5 - 1)
        pixels = pixels.permute(2, 0, 1).unsqueeze(0)
        with torch.no_grad():
            latents = vae.encode(pixels.to("cuda", vae.dtype)).latent_dist.mode()
            b, c, h, w = latents.shape
            latents = latents.view(b, c, h // 2, 2, w // 2, 2).permute(0, 1, 3, 5, 2, 4)
            latents = latents.reshape(b, c * 4, h // 2, w // 2)
            mean = vae.bn.running_mean.view(1, -1, 1, 1).to(latents)
            std = torch.sqrt(vae.bn.running_var.view(1, -1, 1, 1) + vae.config.batch_norm_eps)
            latents = (latents - mean) / std.to(latents)
            noise = torch.randn(
                latents.shape, generator=inputs.get("generator"), device="cpu", dtype=torch.float32
            ).to(latents)
            latents = (1 - level) * latents + level * noise
        for hook in reversed(self.hooks):
            hook.offload()
        return {"latents": latents, "sigmas": sigmas, "num_inference_steps": len(sigmas)}


def start_schedule(steps: int, shift: float, strength: float) -> tuple[list[float], float]:
    """The noise levels left to run when a drawing starts at `strength`, and the level its start
    is noised to.

    The levels are those `Flux3SetTimestepsStep` gives the scheduler, before its shift; the shift
    is applied here only to choose the first one kept, the noisiest not above `strength`. At
    least the last step is always run. Plain Python, so that the unit tests need no numpy.
    """
    gap = (1.0 - 1 / steps) / (steps - 1) if steps > 1 else 0.0
    sigmas = [1.0 - index * gap for index in range(steps)]  # numpy's linspace(1, 1/steps)
    shifted = [shift * sigma / (1 + (shift - 1) * sigma) for sigma in sigmas]
    first = next((i for i, level in enumerate(shifted) if level <= strength), steps - 1)
    return sigmas[first:], shifted[first]


def one_way_turns(stage: Any, device: str, previous: Any) -> Any:
    """accelerate's `cpu_offload_with_hook`, without the copy back to RAM at the end of a turn.

    The hook is accelerate's own, so that diffusers still finds where the pipeline runs. Leaving
    the GPU only drops the GPU copy of the weights (`glaise_worker.offload.CpuHome`).
    """
    from accelerate.hooks import CpuOffload, UserCpuOffloadHook, add_hook_to_module
    from accelerate.utils import send_to_device

    from glaise_worker.offload import CpuHome

    weights = CpuHome(stage)

    class OneWayTurn(CpuOffload):
        def init_hook(self, module: Any) -> Any:
            weights.to_ram()
            return module

        def pre_forward(self, module: Any, *args: Any, **kwargs: Any) -> Any:
            if self.prev_module_hook is not None:
                self.prev_module_hook.offload()
            if weights.device is None:
                weights.to_device(self.execution_device)
            return (
                send_to_device(args, self.execution_device),
                send_to_device(kwargs, self.execution_device),
            )

    hook = OneWayTurn(execution_device=device, prev_module_hook=previous)
    add_hook_to_module(stage, hook, append=True)
    return UserCpuOffloadHook(stage, hook)
