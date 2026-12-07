"""The three drawings of `rasterise.py`, made by nvdiffrast where it is installed.

nvdiffrast is NVIDIA's rasteriser, the one TRELLIS.2's own export uses. Its licence allows
research and evaluation only, so it is not in the images Glaise3D publishes (ADR 0017). Whoever
builds the shape worker themselves may add it, and a request then chooses it (ADR 0039). This
module only translates: the conventions of `rasterise.py` in, the same results out.

nvdiffrast draws in clip space: x and y from -1 to 1, the first row of its picture at y = -1,
and where several triangles cover a pixel the one with the smallest z. For each pixel it answers
the triangle (numbered from 1; 0 where there is none) and two weights, those of the first and of
the second corner.
"""

from __future__ import annotations

import importlib.util
from typing import Any

# Clip space cuts what is at z = -1 or 1 exactly: the depths are kept a little inside.
DEPTH_MARGIN = 0.999

# The CUDA context of nvdiffrast, made at the first drawing and kept: it holds no model, only
# buffers it reuses.
_context: Any = None


def installed() -> bool:
    """Whether nvdiffrast can be imported here. Does not import it: that would load CUDA."""
    return importlib.util.find_spec("nvdiffrast") is not None


def rasterise_uv(uv: Any, faces: Any, size: int) -> tuple[Any, Any]:
    """`rasterise.rasterise_uv`: `uv` in [0, 1], row 0 at v = 0."""
    import torch

    return _draw(uv, torch.zeros_like(uv[:, 0]), faces, size)


def rasterise_view(xy: Any, depth: Any, faces: Any, size: int) -> tuple[Any, Any]:
    """`rasterise.rasterise_view`: `xy` in [0, 1] with y downwards, the smallest depth in front."""
    nearest, farthest = depth.min(), depth.max()
    z = (depth - nearest) / (farthest - nearest).clamp(min=1e-12) * 2 - 1
    return _draw(xy, z * DEPTH_MARGIN, faces, size)


def rasterise_mask(xy: Any, faces: Any, size: int) -> Any:
    """`rasterise.rasterise_mask`: the silhouette of a projected mesh."""
    import torch

    face_map, _ = _draw(xy, torch.zeros_like(xy[:, 0]), faces, size)
    return face_map >= 0


def _draw(xy: Any, z: Any, faces: Any, size: int) -> tuple[Any, Any]:
    import nvdiffrast.torch as dr
    import torch

    global _context
    if _context is None:
        _context = dr.RasterizeCudaContext()
    x, y = xy[:, 0] * 2 - 1, xy[:, 1] * 2 - 1
    clip = torch.stack([x, y, z, torch.ones_like(z)], dim=1).float()[None].contiguous()
    drawn, _ = dr.rasterize(_context, clip, faces.int().contiguous(), (size, size))
    drawn = drawn[0]
    face_map = drawn[..., 3].long() - 1
    first, second = drawn[..., 0], drawn[..., 1]
    weights = torch.stack([first, second, 1 - first - second], dim=-1).clamp(min=0)
    return face_map, weights * (face_map >= 0).unsqueeze(-1)
