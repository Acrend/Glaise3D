"""Everything that touches PyTorch or TRELLIS.2, behind one small object.

`torch`, `trellis2` and `transformers` are imported inside the methods that use them, never at
the top of a module: building the manifest, answering a status request and running the unit tests
then need none of them. The worker receives a backend, and the tests give it a fake one.

Memory placement. TRELLIS.2 is eight networks that work one after the other. In its "low VRAM"
mode they all live in RAM and each one visits the GPU for its own step. The prototype measured
that mode against "everything on the GPU": 6.7 GB of VRAM instead of 21.9 GB at resolution 1024,
for 229 s instead of 212 s on a cold start. It is the only mode here: `to_gpu` and `to_ram` have
almost nothing to move, and a model that is "on the GPU" between two jobs holds no VRAM.
"""

from __future__ import annotations

import gc
import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from glaise_worker import torch_memory

# desc (TRELLIS.2's own name of the sampling stage), steps done, steps in all
OnStep = Callable[[str, int, int], None]

# TRELLIS.2 names its three sizes this way. The two larger ones first sample the shape at 512,
# then refine it ("cascade").
PIPELINE_TYPES = {512: "512", 1024: "1024_cascade", 1536: "1536_cascade"}
# Side of the square the cut-out model reads.
CUT_OUT_SIDE = 1024


@dataclass(frozen=True)
class Folders:
    """Where the files of each repository are on disk (see `weights.py`)."""

    trellis: Path  # microsoft/TRELLIS.2-4B: pipeline.json and ckpts/
    structure_decoder: Path  # microsoft/TRELLIS-image-large: one decoder TRELLIS.2 reuses
    image_encoder: Path  # facebook/dinov3-vitl16-pretrain-lvd1689m
    cut_out: Path  # ZhengPeng7/BiRefNet


class TrellisBackend:
    def open_pipeline(self, folders: Folders) -> Any:
        """Read every network into RAM. Nothing goes to the GPU yet."""
        # TRELLIS.2 reads these when it is imported. The image sets them too; they are repeated
        # here so that the package also works outside the image.
        os.environ.setdefault("ATTN_BACKEND", "sdpa")
        os.environ.setdefault("SPARSE_CONV_BACKEND", "flex_gemm")
        import torch
        from transformers import AutoModelForImageSegmentation
        from trellis2 import models
        from trellis2.modules import image_feature_extractor
        from trellis2.pipelines import Trellis2ImageTo3DPipeline, samplers

        from . import attention

        attention.install()

        # The same steps as `Trellis2ImageTo3DPipeline.from_pretrained`, with two differences:
        # every file is read from a folder that `weights.py` checked (nothing is looked up on
        # the network), and upstream's cut-out model is left out (RMBG-2.0, non-commercial).
        args = json.loads((folders.trellis / "pipeline.json").read_text(encoding="utf-8"))["args"]
        networks = {}
        for name, where in args["models"].items():
            networks[name] = models.from_pretrained(str(_checkpoint(folders, where)))
        pipe = Trellis2ImageTo3DPipeline(networks)
        for stage in ("sparse_structure", "shape_slat", "tex_slat"):
            sampler = args[f"{stage}_sampler"]
            setattr(pipe, f"{stage}_sampler", getattr(samplers, sampler["name"])(**sampler["args"]))
            setattr(pipe, f"{stage}_sampler_params", sampler["params"])
        pipe.shape_slat_normalization = args["shape_slat_normalization"]
        pipe.tex_slat_normalization = args["tex_slat_normalization"]
        encoder = args["image_cond_model"]
        pipe.image_cond_model = getattr(image_feature_extractor, encoder["name"])(
            str(folders.image_encoder)
        )
        pipe.rembg_model = None
        pipe.default_pipeline_type = args.get("default_pipeline_type", "1024_cascade")
        pipe.low_vram = True
        pipe._device = torch.device("cuda")  # where each network goes for its own step

        # TRELLIS.2 closes the holes of the raw mesh with CuMesh right after decoding. CuMesh
        # allocates GPU memory by itself and cannot reuse what PyTorch keeps in its cache: the
        # cache is emptied between the two (the prototype ran out of memory there otherwise).
        decode_textures = pipe.decode_tex_slat

        def decode_textures_then_release(*args: Any, **kwargs: Any) -> Any:
            decoded = decode_textures(*args, **kwargs)
            gc.collect()
            torch.cuda.empty_cache()
            return decoded

        pipe.decode_tex_slat = decode_textures_then_release

        # The repository of the cut-out model holds its own code, which transformers runs: the
        # folder is a revision pinned in `weights.py`, never "the latest".
        pipe.glaise_cut_out = AutoModelForImageSegmentation.from_pretrained(
            str(folders.cut_out), trust_remote_code=True
        ).eval()
        return pipe

    def to_gpu(self, pipe: Any) -> None:
        """Nothing to move: each network goes to the GPU for its own step (see the module)."""

    def to_ram(self, pipe: Any) -> None:
        """Bring back whatever a stopped job left on the GPU, and empty PyTorch's cache."""
        for network in _networks(pipe):
            network.to("cpu")
        gc.collect()
        torch_memory.empty_cache()

    def cut_out(self, pipe: Any, picture: Any) -> Any:
        """An RGB picture in, the same picture with the subject's transparency (RGBA) out."""
        import numpy as np
        import torch
        import torch.nn.functional as F
        from PIL import Image

        network = pipe.glaise_cut_out
        pixels = torch.from_numpy(np.asarray(picture.convert("RGB"))).permute(2, 0, 1).float() / 255
        mean = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1)
        deviation = torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)
        batch = F.interpolate(
            pixels.unsqueeze(0), size=(CUT_OUT_SIDE, CUT_OUT_SIDE), mode="bilinear", antialias=True
        )
        batch = (batch - mean) / deviation
        network.to("cuda")
        try:
            with torch.inference_mode():
                opacity = network(batch.to("cuda"))[-1].sigmoid().float().cpu()
        finally:
            network.to("cpu")
        opacity = F.interpolate(opacity, size=(picture.height, picture.width), mode="bilinear")
        alpha = Image.fromarray((opacity[0, 0].clamp(0, 1) * 255).round().byte().numpy(), "L")
        result = picture.convert("RGB").copy()
        result.putalpha(alpha)
        return result

    def generate(
        self,
        pipe: Any,
        picture: Any,
        resolution: int,
        seed: int,
        on_step: OnStep,
        geometry: dict[str, Any] | None = None,
    ) -> tuple[Any, Any]:
        """Sample a model from a prepared picture. Returns the decoded mesh and its latent.

        `geometry` replaces settings of the two geometry stages (the coarse structure and the
        shape), such as `steps` or `guidance_strength`; the texture stage keeps the model's.

        `on_step` is called at every sampling step; an exception it raises (a cancellation) stops
        the run between two steps.
        """
        import torch
        from trellis2.pipelines.samplers import flow_euler

        # TRELLIS.2 reports its sampling loops through tqdm, which it imports in this module:
        # ours takes its place for the time of this run.
        upstream_tqdm = flow_euler.tqdm
        flow_euler.tqdm = _progress_reporter(on_step)
        try:
            with torch.inference_mode():
                meshes, (shape_latent, texture_latent, grid_size) = pipe.run(
                    picture,
                    seed=seed,
                    preprocess_image=False,
                    sparse_structure_sampler_params=dict(geometry or {}),
                    shape_slat_sampler_params=dict(geometry or {}),
                    pipeline_type=PIPELINE_TYPES[resolution],
                    return_latent=True,
                )
        except BaseException:
            self.to_ram(pipe)  # the network that was working is still on the GPU
            raise
        finally:
            flow_euler.tqdm = upstream_tqdm
        latent = Latent(
            shape=shape_latent.feats.float().cpu().numpy(),
            texture=texture_latent.feats.float().cpu().numpy(),
            coords=shape_latent.coords.cpu().numpy(),
            grid_size=int(grid_size),
        )
        return meshes[0], latent

    def decode(self, pipe: Any, latent: Latent) -> Any:
        """The mesh and its volume again, from a saved latent: seconds instead of a generation."""
        import torch
        from trellis2.modules.sparse import SparseTensor

        try:
            with torch.inference_mode():
                shape = SparseTensor(
                    feats=torch.from_numpy(latent.shape).cuda(),
                    coords=torch.from_numpy(latent.coords).cuda(),
                )
                texture = shape.replace(torch.from_numpy(latent.texture).cuda())
                return pipe.decode_latent(shape, texture, latent.grid_size)[0]
        except BaseException:
            self.to_ram(pipe)
            raise

    def release(self) -> None:
        """After a job: drop what Python no longer references and empty PyTorch's cache."""
        gc.collect()
        torch_memory.empty_cache()


@dataclass
class Latent:
    """What TRELLIS.2 sampled, before decoding: enough to export the model again, differently."""

    shape: Any  # [N, C] features of the shape latent
    texture: Any  # [N, C] features of the texture latent
    coords: Any  # [N, 4] batch index and voxel of each feature
    grid_size: int  # 512, 1024 or 1536

    def save(self, path: Path) -> None:
        import numpy as np

        np.savez_compressed(
            path,
            shape=self.shape,
            texture=self.texture,
            coords=self.coords,
            grid_size=self.grid_size,
        )

    @staticmethod
    def load(path: Path) -> Latent:
        import numpy as np

        # `allow_pickle` stays off: a latent file is data, and must never be able to run code.
        with np.load(path, allow_pickle=False) as stored:
            return Latent(
                shape=stored["shape"],
                texture=stored["texture"],
                coords=stored["coords"],
                grid_size=int(stored["grid_size"]),
            )


def _checkpoint(folders: Folders, where: str) -> Path:
    """The path (without extension) of a checkpoint named in pipeline.json.

    Most are relative to TRELLIS.2's own repository ("ckpts/name"). One is written as
    "microsoft/TRELLIS-image-large/ckpts/name": a file of another repository.
    """
    if where.startswith("ckpts/"):
        return folders.trellis / where
    _organisation, _repository, inside = where.split("/", 2)
    return folders.structure_decoder / inside


def _networks(pipe: Any) -> list[Any]:
    return [*pipe.models.values(), pipe.image_cond_model, pipe.glaise_cut_out]


def _progress_reporter(on_step: OnStep) -> Any:
    """A stand-in for tqdm that forwards each step of a sampling loop to `on_step`."""

    class Reporter:
        def __init__(
            self, iterable: Any = None, desc: str = "", total: int | None = None, **_: Any
        ) -> None:
            self.iterable = iterable
            self.desc = desc
            self.total = total if total is not None else len(iterable)

        def __iter__(self) -> Any:
            on_step(self.desc, 0, self.total)
            for done, item in enumerate(self.iterable, start=1):
                yield item
                on_step(self.desc, done, self.total)

    return Reporter
