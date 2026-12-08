"""The three drawings of `rasterise.py`, made by nvdiffrast where it is installed.

nvdiffrast is NVIDIA's rasteriser, the one TRELLIS.2's own export uses. Its licence allows
research and evaluation only, so it is not in the images Glaise3D publishes (ADR 0017). It gets
here in one of two ways, and a request then chooses it (ADR 0039):

- whoever builds the shape worker themselves may compile it into the image;
- any other worker downloads its wheel when the user accepts that licence in the Models window
  (ADR 0057). The wheel is checked against its SHA-256 and unpacked into the models volume, and
  that folder is put on Python's path: a compiled extension cannot be imported from inside a zip.
  It is found again at every start, and offered as soon as it is there, without a restart.

This module only translates: the conventions of `rasterise.py` in, the same results out.

nvdiffrast draws in clip space: x and y from -1 to 1, the first row of its picture at y = -1,
and where several triangles cover a pixel the one with the smallest z. For each pixel it answers
the triangle (numbered from 1; 0 where there is none) and two weights, those of the first and of
the second corner.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import sys
from collections.abc import Mapping
from typing import Any

from glaise_worker import Archive, archives

# Clip space cuts what is at z = -1 or 1 exactly: the depths are kept a little inside.
DEPTH_MARGIN = 0.999

# The CUDA context of nvdiffrast, made at the first drawing and kept: it holds no model, only
# buffers it reuses.
_context: Any = None

# Compiled into this image (`GLAISE_NVDIFFRAST=1`), or not. Decided once, before a downloaded copy
# can be on the path. Looking for it does not import it: that would load CUDA.
BUILT_IN = importlib.util.find_spec("nvdiffrast") is not None

# The wheel the worker downloads: release 0.4.0 (the commit of docker/workers/shape.Dockerfile),
# compiled by `task build:nvdiffrast-wheel` against the PyTorch of workers/shape/uv.lock for
# Python 3.12, for RTX 30, 40 and 50 cards. It can be loaded only by that PyTorch: a test fails
# when the lock moves it, and a new wheel is then built, published and named here (the steps are
# in docs/src/content/docs/contributing/releases.md). It is published as an asset of a GitHub
# release of its own, beside a copy of its licence, as that licence asks.
BUILT_FOR_TORCH = "2.11.0+cu128"
RELEASE = "nvdiffrast-0.4.0-torch2.11.0-cu128"
PUBLISHED = Archive(
    name="nvdiffrast",
    url=f"https://github.com/Acrend/Glaise3D/releases/download/{RELEASE}/"
    "nvdiffrast-0.4.0-cp312-cp312-linux_x86_64.whl",
    sha256="fb80063e2d87650fdac19dc81920c2f6bdc46a99874ac19f52c07deaf670fa0e",
    size=17_263_253,
)
# Another wheel may be given in their place: one built on this machine, or a copy on a mirror. The
# address may be a path inside the container; the SHA-256 is required, as for the published one.
URL_VARIABLE = "GLAISE_NVDIFFRAST_URL"
SHA256_VARIABLE = "GLAISE_NVDIFFRAST_SHA256"


def wheel_from(environ: Mapping[str, str]) -> Archive:
    """The published wheel, or the one the environment names with its SHA-256."""
    url = environ.get(URL_VARIABLE, "").strip()
    sha256 = environ.get(SHA256_VARIABLE, "").strip().lower()
    if not url and not sha256:
        return PUBLISHED
    if not url or len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
        raise ValueError(
            f"{URL_VARIABLE} and {SHA256_VARIABLE} go together: the address of a nvdiffrast "
            "wheel and its SHA-256 (64 hexadecimal digits, `sha256sum` prints it)."
        )
    return Archive(name=PUBLISHED.name, url=url, sha256=sha256)


WHEEL = wheel_from(os.environ)


def installed() -> bool:
    """Whether nvdiffrast can draw here: compiled into the image, or downloaded and unpacked.

    A downloaded copy is put on Python's path the first time it is seen. Does not import it.
    """
    if BUILT_IN:
        return True
    folder = archives.find_local(WHEEL)
    if folder is None:
        return False
    if str(folder) not in sys.path:
        sys.path.append(str(folder))  # after the image's own packages, which keep precedence
        importlib.invalidate_caches()
    return True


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
