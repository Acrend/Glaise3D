"""Pixal3D projects DINOv3 features into the volume through a camera estimated by MoGe-2."""

from __future__ import annotations

import importlib.util
import json
import math
import os
from pathlib import Path
from typing import Any

from glaise_worker import Licence, Model, Need

from . import weights
from .backend import (
    PIPELINE_TYPES,
    Backend,
    Folders,
    Latent,
    OnStep,
    checkpoint,
    progress_reporter,
    release_before_cumesh,
)

PIXAL_ID = "pixal3d"
# The subject occupies 91% of the frame used by the projection.
PAD = 1.1
NAF_URL = "https://github.com/valeoai/NAF/releases/download/model/naf_release.pth"

PIXAL = Model(
    id=PIXAL_ID,
    title="Pixal3D",
    role="shape",
    variant="bf16",
    summary="Projects the source image into the 3D volume to preserve its viewpoint.",
    # The prototype records MIT for Comfy-Org's weights and MoGe-2, Apache-2.0 for NAF,
    # and a separate EU flag on TencentARC's original weight card that remains unresolved.
    licence=Licence(
        "MIT, with DINOv3 under the DINOv3 License",
        "conditional",
        "https://huggingface.co/Comfy-Org/Pixal3D",
    ),
    # Prototype: 14.2 GiB at 1024/300k faces, 15.16 GiB at 1024/4K; RTX 5090. The worker,
    # 9 December 2026, same card, three pictures at 1024: 15,504 to 15,580 MiB.
    vram_mb=16384,
    # The prototype measured 19 GiB resident. TRELLIS.2's cold budget is used, as the two
    # leave roughly the same RAM occupied; the worker peaked at 21,877 to 35,420 MiB at 1024
    # and 34,104 to 36,050 MiB at 1536 on the pictures below.
    ram_mb=37500,
    parked_ram_mb=19456,
    # Catalogue: 12.3 GB for Pixal + MoGe, plus shared DINOv3 and the three decoders.
    download_mb=13500,
    # A 1536 grid peaked at 24,412 MiB on each of the same three pictures. Planned with the
    # figure for 1024, such a job was let run beside the judge's model and ran out of memory.
    needs=(Need("resolution", 1536, vram_mb=24500, ram_mb=37500),),
    repos=weights.PIXAL_REPOS,
)

COMMON = {
    "model_channels": 1536,
    "cond_channels": 1024,
    "num_blocks": 30,
    "num_heads": 12,
    "mlp_ratio": 5.3334,
    "pe_mode": "rope",
    "share_mod": True,
    "initialization": "scaled",
    "qk_rms_norm": True,
    "qk_rms_norm_cross": True,
    "image_attn_mode": "proj",
    "dtype": "bfloat16",
}
# Pipeline model name to (prefix in the checkpoint, class, constructor settings).
FLOWS = {
    "sparse_structure_flow_model": (
        "structure_model",
        "SparseStructureFlowModel",
        {"resolution": 16, "in_channels": 8, "out_channels": 8},
    ),
    "shape_slat_flow_model_512": (
        "img2shape_512",
        "ElasticSLatFlowModel",
        {"resolution": 32, "in_channels": 32, "out_channels": 32, "proj_in_channels": 2048},
    ),
    "shape_slat_flow_model_1024": (
        "img2shape",
        "ElasticSLatFlowModel",
        {"resolution": 64, "in_channels": 32, "out_channels": 32, "proj_in_channels": 2048},
    ),
    "tex_slat_flow_model_1024": (
        "shape2txt",
        "ElasticSLatFlowModel",
        {"resolution": 64, "in_channels": 64, "out_channels": 32, "proj_in_channels": 2048},
    ),
}
DECODERS = ("sparse_structure_decoder", "shape_slat_decoder", "tex_slat_decoder")
# Pipeline attribute, image side, projection grid, and NAF target side.
EXTRACTORS = (
    ("image_cond_model_ss", 512, 16, None),
    ("image_cond_model_shape_512", 512, 32, 512),
    ("image_cond_model_shape_1024", 1024, 64, 512),
    ("image_cond_model_tex_1024", 1024, 64, 1024),
)


class PixalBackend(Backend):
    def open_pipeline(self, files: tuple[Folders, Path, Path]) -> Any:
        folders, flow_file, moge_file = files
        naf_dir = Path(os.environ.get("NAF_DIR", "/opt/naf"))
        for package in ("pixal3d", "natten", "moge"):
            if importlib.util.find_spec(package) is None:
                raise RuntimeError(f"Pixal3D needs {package}. Rebuild the shape worker image.")
        if not (naf_dir / "hubconf.py").is_file():
            raise RuntimeError("Pixal3D needs NAF. Rebuild the shape worker image.")

        os.environ.setdefault("ATTN_BACKEND", "sdpa")
        os.environ.setdefault("SPARSE_CONV_BACKEND", "flex_gemm")
        import torch
        from pixal3d import models
        from pixal3d.pipelines import Pixal3DImageTo3DPipeline, samplers

        args = json.loads((folders.trellis / "pipeline.json").read_text(encoding="utf-8"))["args"]
        networks = {name: _flow(models, flow_file, *spec) for name, spec in FLOWS.items()}
        for name in DECODERS:
            networks[name] = models.from_pretrained(str(checkpoint(folders, args["models"][name])))

        def sampler(key: str) -> tuple[Any, dict[str, Any]]:
            spec = args[key]
            return getattr(samplers, spec["name"])(**spec["args"]), spec["params"]

        ss, ss_params = sampler("sparse_structure_sampler")
        shape, shape_params = sampler("shape_slat_sampler")
        texture, texture_params = sampler("tex_slat_sampler")
        pipe = Pixal3DImageTo3DPipeline(
            networks,
            ss,
            shape,
            texture,
            ss_params,
            shape_params,
            texture_params,
            shape_slat_normalization=args["shape_slat_normalization"],
            tex_slat_normalization=args["tex_slat_normalization"],
            low_vram=True,
            default_pipeline_type="1024_cascade",
        )
        _attach_extractors(pipe, folders.image_encoder, naf_dir)
        pipe._device = torch.device("cuda")
        pipe._moge_path = moge_file
        pipe._moge = None
        release_before_cumesh(pipe)
        return pipe

    def _networks(self, pipe: Any) -> list[Any]:
        networks = [*pipe.models.values(), *(getattr(pipe, name) for name, *_ in EXTRACTORS)]
        if pipe._moge is not None:
            networks.append(pipe._moge)
        return networks

    def generate(
        self,
        pipe: Any,
        picture: Any,
        resolution: int,
        seed: int,
        on_step: OnStep,
        geometry: dict[str, Any] | None = None,
    ) -> tuple[Any, Latent]:
        import torch
        from pixal3d.pipelines.samplers import flow_euler

        def report(desc: str, done: int, total: int) -> None:
            for stage in ("sparse structure", "shape SLat", "texture SLat"):
                if stage in desc:
                    desc = f"Sampling {stage}"
                    break
            on_step(desc, done, total)

        camera_params = camera(pipe, picture)
        torch.cuda.empty_cache()
        upstream_tqdm = flow_euler.tqdm
        flow_euler.tqdm = progress_reporter(report)
        try:
            with torch.inference_mode():
                meshes, (shape, texture, grid_size) = pipe.run(
                    picture,
                    camera_params=camera_params,
                    seed=seed,
                    preprocess_image=False,
                    sparse_structure_sampler_params=dict(geometry or {}),
                    shape_slat_sampler_params=dict(geometry or {}),
                    pipeline_type=PIPELINE_TYPES[max(1024, resolution)],
                    return_latent=True,
                )
        except BaseException:
            self.to_ram(pipe)
            raise
        finally:
            flow_euler.tqdm = upstream_tqdm
        latent = Latent.from_sample(
            shape, texture, grid_size, engine=PIXAL_ID, camera=camera_params
        )
        return to_internal(meshes[0], latent.grid_size), latent

    def decode(self, pipe: Any, latent: Latent) -> Any:
        from pixal3d.modules.sparse import SparseTensor

        return self._decode(pipe, latent, SparseTensor)


def _flow(models: Any, path: Path, prefix: str, name: str, args: dict[str, Any]) -> Any:
    """Read one diffusion network at a time from the shared checkpoint."""
    from safetensors import safe_open

    model = getattr(models, name)(**COMMON, **args)
    head = f"model.{prefix}."
    with safe_open(str(path), framework="pt", device="cpu") as source:
        state = {
            key[len(head) :]: source.get_tensor(key)
            for key in source.keys()  # noqa: SIM118 (a safetensors handle, not a dict)
            if key.startswith(head)
        }
    unmatched = model.load_state_dict(state, strict=False)
    # RoPE phases are recomputed, so the file does not store them.
    missing = [key for key in unmatched.missing_keys if "rope" not in key]
    extra = unmatched.unexpected_keys
    if missing or extra:
        raise RuntimeError(
            f"Pixal3D weights {prefix}: {len(missing)} missing keys, "
            f"{len(extra)} unexpected keys ({(missing + extra)[:3]})."
        )
    return model.eval()


def _attach_extractors(pipe: Any, image_encoder: Path, naf_dir: Path) -> None:
    import torch
    from pixal3d.trainers.flow_matching.mixins import image_conditioned_proj as icp

    # Share a single DINOv3 (1.2 GB instead of 4.8 GB) and one NAF across the extractors.
    dino_type = icp.DINOv3ViTModel
    dino = dino_type.from_pretrained(str(image_encoder), local_files_only=True)
    naf = torch.hub.load(str(naf_dir), "naf", source="local", pretrained=False, device="cpu")
    # NAF publishes its small checkpoint on GitHub Releases. The SDK's Hub Repo cannot
    # manage it, so use the prototype's Torch Hub checkpoint cache at TORCH_HOME.
    naf.load_state_dict(
        torch.hub.load_state_dict_from_url(NAF_URL, map_location="cpu", weights_only=True)
    )
    naf.eval().requires_grad_(False)

    class SharedDino:
        @staticmethod
        def from_pretrained(_path: str) -> Any:
            return dino

    icp.DINOv3ViTModel = SharedDino
    try:
        for name, side, grid, naf_side in EXTRACTORS:
            extractor = icp.DinoV3ProjFeatureExtractor(
                model_name=str(image_encoder),
                image_size=side,
                grid_resolution=grid,
                use_naf_upsample=naf_side is not None,
                naf_target_size=naf_side,
            )
            if naf_side is not None:
                extractor.naf_model = naf
            setattr(pipe, name, extractor.eval())
    finally:
        icp.DINOv3ViTModel = dino_type


def camera(pipe: Any, picture: Any) -> dict[str, float]:
    """Estimate horizontal field of view from the prepared picture."""
    import numpy as np
    import torch
    from moge.model.v2 import MoGeModel
    from moge.utils.geometry_torch import recover_focal_shift

    if pipe._moge is None:
        pipe._moge = MoGeModel.from_pretrained(pipe._moge_path).eval()
    moge = pipe._moge
    try:
        moge.to("cuda")
        # Follow MoGeModel.infer only as far as the focal length. Its remaining work needs a
        # newer utils3d than the version pinned in the prototype.
        pixels = np.asarray(picture.convert("RGB"), dtype=np.float32) / 255.0
        batch = (
            torch.from_numpy(pixels).permute(2, 0, 1)[None].to(dtype=moge.dtype, device=moge.device)
        )
        aspect = batch.shape[-1] / batch.shape[-2]
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.float16):
            output = moge.forward(batch, num_tokens=int(moge.num_tokens_range[1]))
        mask = output.get("mask")
        focal, _ = recover_focal_shift(
            output["points"].float(), mask > 0.5 if mask is not None else None
        )
        fx = float(focal.flatten()[0]) / 2 * math.sqrt(1 + aspect**2) / aspect
    finally:
        moge.cpu()
    fov = min(max(2 * math.atan(0.5 / fx), 0.05), 2.0)
    return {"camera_angle_x": fov, "distance": 0.5 / math.tan(fov / 2), "mesh_scale": 1.0}


def to_internal(mesh: Any, resolution: int) -> Any:
    """Rotate Y-up vertices and colour voxels into the worker's Z-up coordinates."""
    import torch

    vertices = mesh.vertices
    mesh.vertices = torch.stack(
        (vertices[:, 0], -vertices[:, 2], vertices[:, 1]), dim=1
    ).contiguous()
    coords = mesh.coords
    if coords is not None:
        mesh.coords = torch.stack(
            (coords[:, 0], resolution - 1 - coords[:, 2], coords[:, 1]), dim=1
        ).contiguous()
    return mesh
