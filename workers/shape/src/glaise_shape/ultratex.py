"""UltraTex: six views of a model painted from its picture (ADR 0049).

UltraTex (https://github.com/yiboz2001/UltraTex, MIT) teaches FLUX.2 klein base 9B, by two
LoRAs, to paint a model seen from six sides: it is given the normals of the model in each view
and the picture the model was made from, and answers the base colour (or the metalness and
roughness) of the six views, consistent with one another and with the picture. `repaint.py`
draws the views it is given and lays the views it answers onto the texture.

The files come from `Comfy-Org/UltraTex`, a repackaging of the authors' release that needs no
account: the 9B model in INT8 ConvRot (9.4 GB instead of 18.2), the embedding of the empty prompt
(25 MB instead of the 16 GB text encoder that would compute it), the two LoRAs of the authors,
a distillation LoRA that brings the base model down to a few steps, and the FLUX.2 autoencoder
with UltraTex's own decoder. Each pass follows the settings of the workflow published with that
repository: the base colour in 4 steps with the distillation LoRA at half strength, the metalness
and roughness in 8 steps without it.

What is ported rather than imported: upstream's inference lives in its training scripts, which
also import Accelerate, Diffusers, PEFT and Transformers 5, none of which the worker has or
needs. The parts of `train_flux2.inference` and of `FluxPairedDatasetV2.__getitem__` that
inference uses are written again here (UltraTex, Copyright (c) 2026 Yibo Zhang, MIT License: see
`/opt/ultratex/LICENSE` in the image), with five differences:

- one branch instead of two: upstream runs the conditional and unconditional branches of
  classifier-free guidance as a batch of two, but with an empty prompt both branches receive the
  same input, so the guided prediction is the unconditional one and the second half is waste;
- the target picture is never encoded: only its size matters, and it is all background;
- the LoRAs are applied beside the INT8 weights, not merged into them, so that the two passes
  share one copy of the model;
- the inputs come from memory, and the sampling loop reports each step and can be cancelled;
- the autoencoder spends less memory on the card (`_spare_autoencoder`).

The model, the autoencoder, the token layout and the sparse attention are upstream's own code,
imported from its package (`/opt/ultratex` on the `PYTHONPATH` of the image); two functions of
the autoencoder are replaced, for memory only (`_spare_autoencoder`).

Like the rest of the package, nothing here imports torch or UltraTex at the top of the module.
"""

from __future__ import annotations

import gc
import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from . import repaint

# ─── The files ──────────────────────────────────────────────────────────────────────────────────

REPO_ID = "Comfy-Org/UltraTex"
REVISION = "42368baa82740df7888146a94989eb9f566651bd"
DIT_FILE = "diffusion_models/flux-2-klein-base-9b_int8_convrot.safetensors"
EMBEDDING_FILE = "embeddings/flux-2-klein-9b_empty_prompt.safetensors"
VAE_FILE = "vae/ultratex_flux2_vae_fp32.safetensors"
ALBEDO_LORA_FILE = "loras/ultratex_flux2_klein_9b_albedo_lora_bf16.safetensors"
MATERIAL_LORA_FILE = "loras/ultratex_flux2_klein_9b_metallic_roughness_lora_bf16.safetensors"
DISTILL_LORA_FILE = "loras/flux-2-klein-9b_distill_lora_avg_rank_345_bf16.safetensors"
FILES = (
    DIT_FILE,
    EMBEDDING_FILE,
    VAE_FILE,
    ALBEDO_LORA_FILE,
    MATERIAL_LORA_FILE,
    DISTILL_LORA_FILE,
)

# ─── The views ──────────────────────────────────────────────────────────────────────────────────

VIEW_COUNT = 6
# The order of the views in UltraTex's 2 x 3 canvas, row by row.
CANVAS = (0, 1, 3, 2, 4, 5)
# The sides a view can be painted at, in pixels: one token is 16 pixels. 1024 is upstream's.
# Measured on an RTX 5090 on 2026-12-09 on a character of 973,372 triangles: at 1536 and at 2048
# the six views still agree with one another and with the picture, and are sharper each time;
# since 2026-12-10 (`_spare_autoencoder`), for 4.4 GiB and 10.7 GiB more on the card.
SIDES = (1024, 1536, 2048)
DEFAULT_SIDE = SIDES[0]
TOKEN_PIXELS = 16
# Upstream dilates the token masks by this kernel, so that a token half on the model is painted.
MASK_DILATION = 2
# Sparse attention as upstream configures it: 20 % of the blocks of keys, blocks of 128 queries
# and 64 keys.
SPARSE_TOP_K = 0.20
SPARSE_BLOCK_Q = 128
SPARSE_BLOCK_K = 64


@dataclass(frozen=True)
class Pass:
    """One painting: the LoRA that decides what is painted, and how it is sampled."""

    name: str
    lora: str
    distill: float  # strength of the distillation LoRA under it; 0 leaves it out
    steps: int


ALBEDO = Pass("albedo", ALBEDO_LORA_FILE, distill=0.5, steps=4)
MATERIAL = Pass("material", MATERIAL_LORA_FILE, distill=0.0, steps=8)


@dataclass
class Views:
    """What UltraTex is shown: the model's normals in its six views, and the picture.

    `normals` is [6, S, S, 4], RGBA bytes: RGB the world normal as UltraTex encodes it (see
    `repaint.py`), alpha 255 on the model and 0 elsewhere. Any side S works; twice the side the
    model works at gives soft edges, as upstream's own renders at 2048 do at 1024. `picture` is the
    reference: a square RGBA Pillow image, the subject centred on a transparent background.
    `side` is the side the views are painted at.
    """

    normals: np.ndarray
    picture: Any
    side: int = DEFAULT_SIDE


StepReport = Callable[[int, int], None]  # (steps done, steps in all); may raise to stop


# ─── The model ──────────────────────────────────────────────────────────────────────────────────


@dataclass
class _Lora:
    """One LoRA, read from its file: per layer, its two factors and its scale."""

    layers: dict[str, tuple[Any, Any, float]]  # module name -> (down [r, in], up [out, r], scale)
    deltas: dict[str, Any] = field(default_factory=dict)  # parameter name -> difference


class Painter:
    """UltraTex in memory: read once, moved between RAM and the GPU, used for any number of jobs."""

    rig = repaint.ULTRATEX_RIG
    sides = SIDES

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.model: Any = None
        self.autoencoder: Any = None
        self.context: Any = None  # the embedding of the empty prompt
        self.loras: dict[str, _Lora] = {}
        self.device = "cpu"

    # ─── Memory ─────────────────────────────────────────────────────────────────────────────

    def open(self) -> None:
        """Read every file into RAM. The 9B model stays in INT8 (9.4 GB)."""
        import torch
        from safetensors.torch import load_file

        self.model = _read_model(self.folder / DIT_FILE)
        self.autoencoder = _read_autoencoder(self.folder / VAE_FILE)
        embedding = load_file(str(self.folder / EMBEDDING_FILE))
        self.context = embedding["conditioning"].to(torch.bfloat16)
        for name in (ALBEDO_LORA_FILE, MATERIAL_LORA_FILE, DISTILL_LORA_FILE):
            self.loras[name] = _pinned(_read_lora(self.folder / name, self.model))
        _hook_loras(self.model)

    # ─── What a repaint asks of a painter (see `repaint_job.py`) ────────────────────────────────

    def passes(self, materials: bool) -> tuple[Pass, ...]:
        """The base colour, then the metalness and roughness when asked."""
        return (ALBEDO, MATERIAL) if materials else (ALBEDO,)

    def prepare(
        self,
        positions: Any,
        normals: Any,
        faces: Any,
        frame: repaint.Frame,
        cut_out: Any,
        side: int = DEFAULT_SIDE,
    ) -> Views:
        """The model's normals from the six sides, drawn twice as large as the views will be
        painted (`side`), and the picture centred in a square."""
        return Views(
            repaint.render_normals(positions, normals, faces, frame, size=2 * side),
            repaint.reference(cut_out.convert("RGBA")),
            side,
        )

    def canvas(self, painted: np.ndarray) -> np.ndarray:
        """The six painted views as UltraTex lays them out."""
        return canvas(list(painted))

    def to(self, device: str) -> None:
        """Move the model and the autoencoder. The LoRAs stay in RAM (see `_hook_loras`)."""
        self.model.to(device)
        self.autoencoder.to(device)
        self.device = device

    def close(self) -> None:
        self.model = self.autoencoder = self.context = None
        self.loras.clear()
        gc.collect()

    # ─── Painting ───────────────────────────────────────────────────────────────────────────

    def paint(
        self,
        views: Views,
        which: Pass,
        seed: int,
        on_step: StepReport | None = None,
    ) -> np.ndarray:
        """The six views painted: [6, side, side, 3] bytes, white where the model is not, at the
        side the views ask for.

        The LoRAs are on the card only while the model samples: the autoencoder, which needs
        gigabytes of its own at this size, runs before and after them.
        """
        import torch

        side = views.side
        inputs = prepare(views, side)
        with torch.inference_mode():
            encoded = self._encode(inputs, side)
            torch.cuda.empty_cache()
            self._wear(which)
            try:
                latents = self._denoise(encoded, which.steps, seed, on_step, side)
            finally:
                self._wear(None)
            return self._decode(latents, encoded, inputs)

    def _wear(self, which: Pass | None) -> None:
        """Put on the LoRAs of a pass (or take them all off), on the device of the model."""
        import torch

        for module in self.model.modules():
            if hasattr(module, "_glaise_loras"):
                module._glaise_loras = []
        for lora in self.loras.values():
            _apply_deltas(self.model, lora, sign=0.0)
        if which is None:
            torch.cuda.empty_cache()
            return
        worn = [(self.loras[which.lora], 1.0)]
        if which.distill > 0:
            worn.append((self.loras[DISTILL_LORA_FILE], which.distill))
        for lora, strength in worn:
            for name, (down, up, scale) in lora.layers.items():
                module = self.model.get_submodule(name)
                module._glaise_loras.append((down, up, scale * strength))
            _apply_deltas(self.model, lora, sign=strength)

    def _encode(self, inputs: Inputs, side: int) -> _Encoded:
        """What the model is given besides the noise: the references, the prompt, the layout."""
        import torch
        from ultratex.backbones.flux2.sampling import batched_prc_img, batched_prc_txt

        device, autoencoder = self.device, self.autoencoder
        # The references: the normals of the six views as one canvas, then the picture.
        normals = _encode_canvas(inputs.normals.to(device), autoencoder)
        normal_tokens, normal_ids = batched_prc_img(normals)
        picture = autoencoder.encode(inputs.picture.to(device).float())
        picture_tokens, picture_ids = batched_prc_img(picture)
        references = []
        for index, (tokens, ids, mask) in enumerate(
            (
                (normal_tokens, normal_ids, inputs.normal_tokens),
                (picture_tokens, picture_ids, inputs.picture_tokens),
            )
        ):
            ids = ids.clone()
            ids[..., 0] = 10 * (index + 1)  # each reference has a time coordinate of its own
            kept = _foreground(mask, tokens.shape[1], device)
            references.append((_gather(tokens, kept), _gather(ids, kept)))
        context, context_ids = batched_prc_txt(self.context.to(device))

        # The target has the size of the normals canvas, and its background is kept as the
        # autoencoder writes a black picture.
        black = torch.full((1, 3, side, side), -1.0, device=device)
        background, _ = batched_prc_img(autoencoder.encode(black).repeat(1, 1, 2, 3))
        _, target_ids = batched_prc_img(torch.zeros_like(normals))
        painted = _foreground(inputs.target_tokens, background.shape[1], device)
        return _Encoded(
            reference_tokens=torch.cat([t for t, _ in references], dim=1).to(torch.bfloat16),
            reference_ids=torch.cat([ids for _, ids in references], dim=1),
            context=context,
            context_ids=context_ids,
            background=background,
            painted=painted,
            painted_ids=_gather(target_ids, painted),
            grid=(normals.shape[2], normals.shape[3]),
        )

    def _denoise(
        self, encoded: _Encoded, steps: int, seed: int, on_step: StepReport | None, side: int
    ) -> Any:
        """The latents of the target tokens, sampled from noise in `steps` steps."""
        import torch
        from ultratex.backbones.flux2.model import configure_sparse_attention

        device, model = self.device, self.model
        configure_sparse_attention(
            enabled=True,
            head_dim=model.hidden_size // model.num_heads,
            topk=SPARSE_TOP_K,
            blkq=SPARSE_BLOCK_Q,
            blkk=SPARSE_BLOCK_K,
        )
        generator = torch.Generator(device=device).manual_seed(seed)
        noise = torch.randn(
            encoded.background.shape, generator=generator, device=device, dtype=torch.bfloat16
        )
        x = _gather(noise, encoded.painted)
        del noise
        # Upstream's schedule counts the sequence of a canvas of 2 x 3 views as FLUX.1 did.
        sequence = (3 * side // 8) * (2 * side // 8) // (16 * 16)
        times = schedule(steps, sequence)
        for step, (now, after) in enumerate(itertools.pairwise(times)):
            t = torch.full((1,), now, dtype=torch.bfloat16, device=device)
            prediction = model(
                x=torch.cat([x, encoded.reference_tokens], dim=1),
                x_ids=torch.cat([encoded.painted_ids, encoded.reference_ids], dim=1),
                timesteps=t,
                ctx=encoded.context,
                ctx_ids=encoded.context_ids,
                guidance=None,
            )[:, : x.shape[1]]
            x = (x + (after - now) * prediction).to(torch.bfloat16)
            del prediction
            if on_step is not None:
                on_step(step + 1, steps)
        return x

    def _decode(self, latents: Any, encoded: _Encoded, inputs: Inputs) -> np.ndarray:
        """The six views as pictures, from the latents of the target tokens."""
        import torch

        painted = encoded.painted[..., None].expand_as(latents)
        x = encoded.background.to(latents.dtype).scatter(1, painted, latents)
        rows, columns = encoded.grid
        grid = x.float().reshape(1, rows, columns, -1).permute(0, 3, 1, 2)
        # One view at a time, as upstream decodes: a whole canvas would need far more memory.
        tiles = []
        for row in grid.chunk(2, dim=-2):
            for tile in row.chunk(3, dim=-1):
                decoded = self.autoencoder.decode(tile).float().clamp(-1, 1)[0]
                tiles.append(((decoded.permute(1, 2, 0) + 1) * 127.5).to(torch.uint8).cpu())
                del decoded
        pictures = torch.stack(tiles).numpy()
        views = np.empty_like(pictures)
        for cell, view in enumerate(CANVAS):
            views[view] = pictures[cell]
        views[~inputs.full_masks] = 255
        return views


@dataclass
class _Encoded:
    """The tensors of one painting that do not change from one step to the next, on the GPU."""

    reference_tokens: Any  # [1, n, C] bfloat16: the normals, then the picture
    reference_ids: Any
    context: Any  # the empty prompt
    context_ids: Any
    background: Any  # [1, 6 views of tokens, C]: what the autoencoder makes of black
    painted: Any  # [1, m]: the indices of the target tokens that are painted
    painted_ids: Any
    grid: tuple[int, int]  # rows and columns of tokens of the canvas


# ─── The inputs, as upstream's dataset prepares them ────────────────────────────────────────────


@dataclass
class Inputs:
    """The tensors of one painting, on the CPU."""

    normals: Any  # [1, 3, 2 side, 3 side] in -1..1: the canvas of normals on white
    picture: Any  # [1, 3, side, side] in -1..1: the reference on white
    target_tokens: Any  # [2 side / 16, 3 side / 16] bool: the tokens to paint
    normal_tokens: Any  # the same for the normals
    picture_tokens: Any  # [side / 16, side / 16] bool: the tokens of the picture
    full_masks: np.ndarray  # [6, side, side] bool: the model in each view


def prepare(views: Views, side: int = DEFAULT_SIDE) -> Inputs:
    """The tensors upstream's `FluxPairedDatasetV2` gives for one object, at inference.

    Each view is resized to `side` (bilinear), its colours laid on white through its own alpha;
    the token masks are the alpha resized to a sixteenth (bilinear), anything above zero, then
    dilated by a 2 x 2 kernel. The target and the normals share the model's silhouette.
    """
    import torch
    from PIL import Image

    if views.normals.shape[0] != VIEW_COUNT or views.normals.shape[-1] != 4:
        raise ValueError(f"expected [6, S, S, 4] normals, got {views.normals.shape}")
    small = side // TOKEN_PIXELS
    pictures, tokens, full = [], [], []
    for rgba in views.normals:
        image = Image.fromarray(np.ascontiguousarray(rgba), "RGBA")
        tokens.append(_token_mask(image, small))
        big = image.resize((side, side), Image.Resampling.BILINEAR)
        pictures.append(_on_white(big))
        full.append(np.asarray(big.getchannel("A")) > 0)
    normal_canvas = canvas(pictures)
    token_canvas = canvas(tokens)

    picture = views.picture.convert("RGBA").resize((side, side), Image.Resampling.BILINEAR)
    picture_tokens = _token_mask(picture, small)
    return Inputs(
        normals=_tensor(normal_canvas),
        picture=_tensor(_on_white(picture)),
        target_tokens=torch.from_numpy(token_canvas),
        normal_tokens=torch.from_numpy(token_canvas),
        picture_tokens=torch.from_numpy(picture_tokens),
        full_masks=np.stack(full),
    )


def _token_mask(image: Any, small: int) -> np.ndarray:
    import cv2
    from PIL import Image

    alpha = np.asarray(image.getchannel("A").resize((small, small), Image.Resampling.BILINEAR))
    kernel = np.ones((MASK_DILATION, MASK_DILATION), np.uint8)
    return cv2.dilate((alpha > 0).astype(np.uint8), kernel, iterations=1).astype(bool)


def _on_white(image: Any) -> np.ndarray:
    from PIL import Image

    white = Image.new("RGB", image.size, (255, 255, 255))
    white.paste(image, mask=image.getchannel("A"))
    return np.asarray(white)


def canvas(views: list[np.ndarray]) -> np.ndarray:
    """Six views in UltraTex's 2 x 3 order."""
    top = np.concatenate([views[index] for index in CANVAS[:3]], axis=1)
    bottom = np.concatenate([views[index] for index in CANVAS[3:]], axis=1)
    return np.concatenate([top, bottom], axis=0)


def _tensor(pixels: np.ndarray) -> Any:
    """[H, W, 3] bytes to [1, 3, H, W] in -1..1, as `ToTensor` then `Normalize(0.5, 0.5)`."""
    import torch

    pixels = torch.from_numpy(np.array(pixels))  # a copy: Pillow's arrays are read-only
    return (pixels.permute(2, 0, 1).float() / 127.5 - 1).unsqueeze(0)


# ─── Sampling helpers (upstream's, see the top of this file) ────────────────────────────────────


def schedule(steps: int, sequence: int, base: float = 0.5, top: float = 1.15) -> list[float]:
    """Times from 1 to 0, shifted towards the noisy end as the sequence grows (UNO's schedule)."""
    slope = (top - base) / (4096 - 256)
    mu = slope * sequence + base - slope * 256
    times = []
    for index in range(steps + 1):
        t = 1 - index / steps
        times.append(0.0 if t <= 0 else math.exp(mu) / (math.exp(mu) + (1 / t - 1)))
    return times


def _foreground(mask: Any, count: int, device: Any) -> Any:
    """The indices of the tokens a mask keeps, as a [1, n] tensor."""
    flat = mask.reshape(-1).to(device).bool()
    if flat.shape[0] != count:
        raise ValueError(f"a mask of {flat.shape[0]} cells for {count} tokens")
    if not flat.any():
        raise ValueError("nothing of the model is seen in the views")
    return flat.nonzero(as_tuple=True)[0].unsqueeze(0)


def _gather(sequence: Any, indices: Any) -> Any:
    return sequence.gather(1, indices[..., None].expand(-1, -1, sequence.shape[-1]))


def _encode_canvas(canvas: Any, autoencoder: Any) -> Any:
    """Encode the six views one by one and put the latents back in the canvas, as upstream does."""
    import torch

    rows = []
    for row in canvas.float().chunk(2, dim=-2):
        rows.append(torch.cat([autoencoder.encode(tile) for tile in row.chunk(3, dim=-1)], dim=-1))
    return torch.cat(rows, dim=-2)


# ─── Reading the files ──────────────────────────────────────────────────────────────────────────


def _read_model(path: Path) -> Any:
    """FLUX.2 klein 9B, built empty, its linear layers attached in INT8 and the rest assigned."""
    import torch
    from safetensors import safe_open
    from ultratex.backbones.flux2.model import Flux2, Klein9BParams

    from glaise_worker import int8_convrot

    with safe_open(str(path), framework="pt", device="cpu") as handle:
        plain, quantised = int8_convrot.read(int8_convrot.lazy(handle))
    with torch.device("meta"):
        model = Flux2(Klein9BParams()).to(torch.bfloat16)
    for key, weight in quantised.items():
        layer = model.get_submodule(key.removesuffix(".weight"))
        int8_convrot.attach(layer, weight, torch.bfloat16)
    plain = {key: value.to(torch.bfloat16) for key, value in plain.items()}
    result = model.load_state_dict(plain, strict=False, assign=True)
    attached = {f"{key[: -len('.weight')]}.{buffer}" for key in quantised for buffer in BUFFERS}
    missing = [key for key in result.missing_keys if key not in attached]
    if missing or result.unexpected_keys:
        raise RuntimeError(
            f"UltraTex model: {len(missing)} weights missing, {len(result.unexpected_keys)} "
            f"unexpected ({(missing + list(result.unexpected_keys))[:3]})"
        )
    return model.eval().requires_grad_(False)


BUFFERS = ("weight_int8", "weight_int8_scale")


def _read_autoencoder(path: Path) -> Any:
    """The FLUX.2 autoencoder with UltraTex's decoder, in FP32 as upstream runs it."""
    import torch
    from safetensors.torch import load_file
    from ultratex.backbones.flux2 import autoencoder as upstream

    _spare_autoencoder(upstream)
    with torch.device("meta"):
        autoencoder = upstream.AutoEncoder(upstream.AutoEncoderParams())
    autoencoder.load_state_dict(load_file(str(path)), strict=True, assign=True)
    return autoencoder.float().eval().requires_grad_(False)


def _spare_autoencoder(upstream: Any) -> None:
    """Replace two functions of upstream's autoencoder module with ones that need less memory.

    The autoencoder runs in FP32 on each whole view: at 2048 pixels one activation of its first
    level is 2 GiB (128 channels of 2048 x 2048 floats). It, not the 9B model, sets the peak of a
    repaint at the larger sides. Measured on an RTX 5090 on 2026-12-10 (both passes, PyTorch's
    reserved peak), the two changes take a repaint from 14.3 to 13.1 GiB at 1024, from 20.2 to
    17.4 GiB at 1536 and from 25.6 to 23.7 GiB at 2048:

    - the activation (`swish`) is computed in place. Upstream's `x * sigmoid(x)` makes two more
      tensors of the size of `x`; every call of it is on the fresh output of a GroupNorm that
      nothing else reads, so overwriting it is safe. The fused kernel rounds differently: the
      painted views differ from upstream's by a PSNR of 51 to 57 dB;
    - the encoder keeps only the activation it works on. Upstream's `Encoder.forward` appends
      every activation to a list it only ever reads the last element of, so the activations of
      every level stay on the card until the encoder ends (2.9 GiB at 2048). It does the same
      operations in the same order: alone, this change leaves the output the same, bit for bit.

    The module is changed, not one autoencoder: in the worker, only UltraTex imports it. Calling
    this twice changes nothing more. Both functions are for inference only: an in-place
    activation would break a gradient.
    """
    upstream.swish = _swish_in_place
    upstream.Encoder.forward = _encoder_forward


def _swish_in_place(x: Any) -> Any:
    import torch

    return torch.nn.functional.silu(x, inplace=True)


def _encoder_forward(self: Any, x: Any) -> Any:
    """Upstream's `Encoder.forward` (UltraTex, MIT), each activation dropped once the next one is
    computed instead of kept in a list."""
    h = self.conv_in(x)
    for i_level in range(self.num_resolutions):
        for i_block in range(self.num_res_blocks):
            h = self.down[i_level].block[i_block](h)
            if len(self.down[i_level].attn) > 0:
                h = self.down[i_level].attn[i_block](h)
        if i_level != self.num_resolutions - 1:
            h = self.down[i_level].downsample(h)
    h = self.mid.block_1(h)
    h = self.mid.attn_1(h)
    h = self.mid.block_2(h)
    h = self.norm_out(h)
    h = _swish_in_place(h)
    h = self.conv_out(h)
    return self.quant_conv(h)


# LoRA files come in two namings: PEFT's (`base_model.model.<layer>.lora_A.default.weight`,
# scale 1 since UltraTex trains with alpha equal to the rank) and the one of the distillation
# LoRA (`diffusion_model.<layer>.lora_down.weight`, `.lora_up.weight`, `.alpha`, and `.diff` for
# a parameter given as a plain difference).
PEFT_PREFIX = "base_model.model."
PLAIN_PREFIX = "diffusion_model."


def _read_lora(path: Path, model: Any) -> _Lora:
    import torch
    from safetensors.torch import load_file

    tensors = load_file(str(path))
    lora = _Lora(layers={})
    names = {name for name, _ in model.named_modules()}
    parameters = {name for name, _ in model.named_parameters()}
    for key, tensor in tensors.items():
        if key.startswith(PEFT_PREFIX) and ".lora_A." in key:
            layer = key[len(PEFT_PREFIX) :].split(".lora_A.")[0]
            up = tensors[key.replace(".lora_A.", ".lora_B.")]
            lora.layers[layer] = (tensor.to(torch.bfloat16), up.to(torch.bfloat16), 1.0)
        elif key.startswith(PLAIN_PREFIX) and key.endswith(".lora_down.weight"):
            layer = key[len(PLAIN_PREFIX) : -len(".lora_down.weight")]
            up = tensors[f"{PLAIN_PREFIX}{layer}.lora_up.weight"]
            alpha = tensors.get(f"{PLAIN_PREFIX}{layer}.alpha")
            rank = tensor.shape[0]
            scale = float(alpha) / rank if alpha is not None else 1.0
            lora.layers[layer] = (tensor.to(torch.bfloat16), up.to(torch.bfloat16), scale)
        elif key.startswith(PLAIN_PREFIX) and key.endswith(".diff"):
            # A norm of FLUX.2 calls its parameter `scale`; a linear layer, `weight`.
            stem = key[len(PLAIN_PREFIX) : -len(".diff")]
            candidates = [f"{stem}.{name}" for name in ("scale", "weight")]
            parameter = next((name for name in candidates if name in parameters), None)
            if parameter is None:
                raise RuntimeError(f"{path.name}: no parameter {stem} in the model")
            lora.deltas[parameter] = tensor.to(torch.bfloat16)
    unknown = [layer for layer in lora.layers if layer not in names]
    if unknown or not lora.layers:
        raise RuntimeError(f"{path.name}: {len(unknown)} layers not in the model ({unknown[:3]})")
    return lora


def _hook_loras(model: Any) -> None:
    """Every linear layer adds what the LoRAs worn give it: x A^T B^T, times their scale.

    The factors stay in RAM and are copied to the layer's device when it runs: 2.3 GB for the
    base colour pass, which a card of 16 GB cannot hold beside the model and the activations,
    and a copy that takes about a tenth of a second per step from pinned memory.
    """
    import torch

    def add_loras(module: Any, args: tuple[Any, ...], output: Any) -> Any:
        # Added in place: at 40,000 tokens the output of one layer is up to a gigabyte, and a
        # sum would make two more of them.
        flat = output.view(-1, output.shape[-1])
        for stored_down, stored_up, scale in module._glaise_loras:
            down = stored_down.to(output.device, non_blocking=True)
            up = stored_up.to(output.device, non_blocking=True)
            low = args[0].reshape(-1, down.shape[1]).to(down.dtype) @ down.T
            flat.addmm_(low.to(output.dtype), up.T.to(output.dtype), alpha=scale)
        return output

    for module in model.modules():
        if isinstance(module, torch.nn.Linear):
            module._glaise_loras = []
            module.register_forward_hook(add_loras)


def _pinned(lora: _Lora) -> _Lora:
    """The same LoRA, its factors in page-locked memory, from which copies to the GPU are fast."""
    import torch

    if not torch.cuda.is_available():
        return lora
    lora.layers = {
        name: (down.pin_memory(), up.pin_memory(), scale)
        for name, (down, up, scale) in lora.layers.items()
    }
    return lora


def _apply_deltas(model: Any, lora: _Lora, sign: float) -> None:
    """Add a LoRA's plain differences at `sign` times their value; 0 restores the originals."""
    import torch

    if not lora.deltas:
        return
    originals = getattr(lora, "_originals", None)
    if originals is None:
        originals = {name: model.get_parameter(name).detach().cpu().clone() for name in lora.deltas}
        lora._originals = originals  # type: ignore[attr-defined]
    with torch.no_grad():
        for name, delta in lora.deltas.items():
            parameter = model.get_parameter(name)
            value = originals[name].to(parameter.device)
            if sign:
                value = value + sign * delta.to(parameter.device)
            parameter.copy_(value)
