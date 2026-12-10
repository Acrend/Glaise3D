"""MV-Adapter: paints a model's six sides from its picture and its geometry (ADR 0054).

MV-Adapter adds multi-view attention to Stable Diffusion XL. Its "image and geometry to
multi-view" weights paint six views of a model at once, consistent with one another and with a
reference picture, guided by the model's position and normal maps in each view. Unlike UltraTex,
everything it runs on allows commercial use (SDXL under the CreativeML Open RAIL++-M licence,
its use-based restrictions included); it paints colours only, no metalness or roughness.

What upstream's `scripts/inference_ig2mv_sdxl.py` does, kept as it is:

- SDXL base in fp16 with the fp16-fix autoencoder, the scheduler shifted by `ShiftSNRScheduler`
  (interpolated, scale 8), the custom adapter with row and column multi-view attention;
- six orthographic views 768 pixels square by default (the rig in `repaint.py`), the model in a
  box of side 1; the control image is the position map (+0.5) beside the normal map
  ((n + 1) / 2), both 0.5 where the model is not;
- the reference picture: the subject's bounding box, its long side 0.9 of the view, on grey;
- 50 steps, guidance 3, the prompt "high quality" and upstream's negative prompt.

Upstream then enlarges the views with Real-ESRGAN and fills unseen texels with LaMa; here the
bake of `repaint.py` lays the views onto the model's own UV layout, and unseen texels keep the
model's colour, as for UltraTex. For more detail the views are painted larger instead (`SIDES`).

Upstream's package is copied into the shape image at a pinned commit (Apache-2.0) and imported
from there: its pipeline, adapter loader, attention processors and scheduler need only diffusers,
transformers, einops and safetensors.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from . import repaint

SDXL_REPO = "stabilityai/stable-diffusion-xl-base-1.0"
SDXL_REVISION = "462165984030d82259a11f4367a4eed129e94a7b"
# The fp16 variant of every part but the autoencoder, which comes from the repository below.
SDXL_FILES = (
    "model_index.json",
    "scheduler/scheduler_config.json",
    "text_encoder/config.json",
    "text_encoder/model.fp16.safetensors",
    "text_encoder_2/config.json",
    "text_encoder_2/model.fp16.safetensors",
    "tokenizer/merges.txt",
    "tokenizer/special_tokens_map.json",
    "tokenizer/tokenizer_config.json",
    "tokenizer/vocab.json",
    "tokenizer_2/merges.txt",
    "tokenizer_2/special_tokens_map.json",
    "tokenizer_2/tokenizer_config.json",
    "tokenizer_2/vocab.json",
    "unet/config.json",
    "unet/diffusion_pytorch_model.fp16.safetensors",
)
VAE_REPO = "madebyollin/sdxl-vae-fp16-fix"
VAE_REVISION = "207b116dae70ace3637169f1ddd2434b91b3a8cd"
VAE_FILES = ("config.json", "diffusion_pytorch_model.safetensors")
ADAPTER_REPO = "huanngzh/mv-adapter"
ADAPTER_REVISION = "6de4033df6b53366f3c009d22f5ec434bb55e59f"
ADAPTER_FILE = "mvadapter_ig2mv_sdxl.safetensors"

VIEW_COUNT = 6
# The sides a view can be painted at, in pixels. 768 is upstream's and what the adapter was
# trained at. 1024 is SDXL's own size: measured on an RTX 5090 on 2026-12-09 on a character of
# 973,372 triangles, its views agree as well with one another and with the picture and are
# visibly sharper, for 5.5 GB more on the card; 1536 ran out of memory on 32 GB.
SIDES = (768, 1024)
DEFAULT_SIDE = SIDES[0]
STEPS = 50
GUIDANCE = 3.0
PROMPT = "high quality"
NEGATIVE_PROMPT = "watermark, ugly, deformed, noisy, blurry, low contrast"
REFERENCE_FILL = 0.9
SHIFT_SCALE = 8.0


@dataclass(frozen=True)
class Pass:
    """One painting. MV-Adapter has one: the colours."""

    name: str
    steps: int


PAINT = Pass("albedo", STEPS)


@dataclass
class Views:
    """What MV-Adapter is shown: `control`, [6, 6, S, S] floats in 0..1 on the CPU (position
    map then normal map, per view), and `picture`, the reference as an RGB Pillow image."""

    control: Any
    picture: Any


@dataclass(frozen=True)
class Folders:
    """Where the three repositories' files are on disk."""

    sdxl: Path
    vae: Path
    adapter: Path


class Painter:
    """MV-Adapter in memory: read once, moved between RAM and the GPU, used for many jobs."""

    rig = repaint.MV_ADAPTER_RIG
    sides = SIDES

    def __init__(self, folders: Folders) -> None:
        self.folders = folders
        self.pipe: Any = None
        self.prompt: dict[str, Any] = {}  # the prompt's embeddings, encoded once
        self.device = "cpu"

    # ─── Memory ─────────────────────────────────────────────────────────────────────────────

    def open(self) -> None:
        """Read SDXL, the autoencoder and the adapter into RAM, in fp16."""
        import torch
        from diffusers import AutoencoderKL
        from mvadapter.models.attention_processor import DecoupledMVRowColSelfAttnProcessor2_0
        from mvadapter.pipelines.pipeline_mvadapter_i2mv_sdxl import MVAdapterI2MVSDXLPipeline
        from mvadapter.schedulers.scheduling_shift_snr import ShiftSNRScheduler

        autoencoder = AutoencoderKL.from_pretrained(self.folders.vae, torch_dtype=torch.float16)
        pipe = MVAdapterI2MVSDXLPipeline.from_pretrained(
            self.folders.sdxl, vae=autoencoder, variant="fp16", torch_dtype=torch.float16
        )
        pipe.scheduler = ShiftSNRScheduler.from_scheduler(
            pipe.scheduler, shift_mode="interpolated", shift_scale=SHIFT_SCALE
        )
        pipe.init_custom_adapter(
            num_views=VIEW_COUNT, self_attn_processor=DecoupledMVRowColSelfAttnProcessor2_0
        )
        pipe.load_custom_adapter(str(self.folders.adapter), weight_name=ADAPTER_FILE)
        self.prompt = _encode_prompt(pipe)
        # The prompts never change: their embeddings are kept, the two text encoders (1.5 GB)
        # are not, neither in RAM nor on the card.
        pipe.register_modules(text_encoder=None, text_encoder_2=None)
        pipe.to(dtype=torch.float16)
        pipe.cond_encoder.to(dtype=torch.float16)
        pipe.enable_vae_slicing()
        pipe.set_progress_bar_config(disable=True)
        self.pipe = pipe

    def to(self, device: str) -> None:
        self.pipe.to(device)
        self.pipe.cond_encoder.to(device)
        self.device = device

    def close(self) -> None:
        self.pipe = None
        self.prompt = {}

    # ─── What a repaint asks of a painter (see `repaint_job.py`) ────────────────────────────────

    def passes(self, materials: bool) -> tuple[Pass, ...]:
        """The colours only: MV-Adapter paints no metalness or roughness."""
        del materials
        return (PAINT,)

    def prepare(
        self,
        positions: Any,
        normals: Any,
        faces: Any,
        frame: repaint.Frame,
        cut_out: Any,
        side: int = DEFAULT_SIDE,
    ) -> Views:
        """The position and normal maps of the six views, `side` pixels square, and the
        reference picture at the same size, as upstream prepares them."""
        import torch

        control = torch.empty((VIEW_COUNT, 6, side, side), dtype=torch.float32)
        views = repaint.geometry_views(positions, normals, faces, frame, side, self.rig)
        for view, (mask, point, normal) in enumerate(views):
            maps = torch.zeros((side, side, 6), dtype=torch.float32, device=point.device)
            maps[mask] = torch.cat((point, normal), dim=1)
            maps[..., :3] += 0.5
            maps[..., 3:] = maps[..., 3:] / 2 + 0.5
            control[view] = maps.clamp(0, 1).permute(2, 0, 1).cpu()
        return Views(control, reference(cut_out, side))

    def canvas(self, painted: np.ndarray) -> np.ndarray:
        """The six painted views in two rows of three, in the rig's order."""
        return np.concatenate(
            [np.concatenate(list(painted[:3]), axis=1), np.concatenate(list(painted[3:]), axis=1)],
            axis=0,
        )

    def paint(
        self,
        views: Views,
        which: Pass,
        seed: int,
        on_step: Callable[[int, int], None] | None = None,
    ) -> np.ndarray:
        """Paint the six views at the size of their control maps: [6, S, S, 3] bytes, in the
        rig's order."""
        import torch

        side = views.control.shape[-1]

        def step(pipe: Any, index: int, timestep: Any, kwargs: dict[str, Any]) -> dict[str, Any]:
            del pipe, timestep
            if on_step is not None:
                on_step(index + 1, which.steps)  # raises to cancel between two steps
            return kwargs

        with torch.inference_mode():
            prompt = {name: value.to(self.device) for name, value in self.prompt.items()}
            images = self.pipe(
                prompt=None,
                **prompt,
                height=side,
                width=side,
                num_inference_steps=which.steps,
                guidance_scale=GUIDANCE,
                num_images_per_prompt=VIEW_COUNT,
                control_image=views.control.to(self.device, torch.float16),
                control_conditioning_scale=1.0,
                reference_image=views.picture,
                reference_conditioning_scale=1.0,
                generator=torch.Generator(device=self.device).manual_seed(seed),
                callback_on_step_end=step,
                output_type="np",
            ).images
        torch.cuda.empty_cache()
        return (np.asarray(images) * 255 + 0.5).clip(0, 255).astype(np.uint8)


def _encode_prompt(pipe: Any) -> dict[str, Any]:
    """The prompt and the negative prompt through SDXL's two text encoders, once, on the CPU
    in fp32 (half precision on a CPU is slow), kept in fp16 for the pipeline."""
    import torch

    for encoder in (pipe.text_encoder, pipe.text_encoder_2):
        encoder.to(dtype=torch.float32)
    with torch.inference_mode():
        positive, negative, pooled, negative_pooled = pipe.encode_prompt(
            PROMPT,
            device="cpu",
            num_images_per_prompt=1,
            do_classifier_free_guidance=True,
            negative_prompt=NEGATIVE_PROMPT,
        )
    return {
        "prompt_embeds": positive.to(torch.float16),
        "negative_prompt_embeds": negative.to(torch.float16),
        "pooled_prompt_embeds": pooled.to(torch.float16),
        "negative_pooled_prompt_embeds": negative_pooled.to(torch.float16),
    }


def reference(cut_out: Any, side: int = DEFAULT_SIDE) -> Any:
    """Upstream's `preprocess_image`: the subject's bounding box, its long side `REFERENCE_FILL`
    of the view, centred on grey (0.5)."""
    from PIL import Image

    rgba = cut_out.convert("RGBA")
    bounds = rgba.getchannel("A").getbbox()
    if bounds is None:
        raise ValueError("The reference picture must have a visible subject.")
    subject = rgba.crop(bounds)
    width, height = subject.size
    scale = side * REFERENCE_FILL / max(width, height)
    size = (max(1, int(width * scale)), max(1, int(height * scale)))
    subject = subject.resize(size, Image.Resampling.BICUBIC)
    canvas = Image.new("RGBA", (side, side), (127, 127, 127, 255))  # 0.5, as upstream rounds it
    canvas.alpha_composite(subject, ((side - size[0]) // 2, (side - size[1]) // 2))
    return canvas.convert("RGB")
