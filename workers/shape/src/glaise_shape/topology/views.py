"""What the cameras of a study see: depth buffers, grey renders and the textured front picture.

The lab cast one ray per pixel with Open3D. Here the worker's own rasteriser (`rasterise.py`, on
the CPU) finds the triangle each pixel sees, and the ray of that pixel is then met with the plane
of that triangle: the depth along the optical axis and the point inside the triangle come out as
a ray caster gives them. The camera convention is that of `study.py`: the ray of pixel (column,
row) leaves the eye towards (column - size/2 + 0.5, size/2 - 0.5 - row, -focal) in camera axes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from PIL import Image
from scipy import ndimage

from .study import Study

# A triangle with a corner nearer to the eye than this share of the eye's distance to the middle
# of the head is not drawn: a rasteriser cannot draw what passes behind the eye. Nothing that
# close can be in the frame of a study, whose cameras stand several head sizes away.
NEAR = 0.01


@dataclass
class Hits:
    """What the ray of each pixel of a view meets first."""

    face: np.ndarray  # [S, S] the triangle met, -1 where nothing is
    depth: np.ndarray  # [S, S] float32, along the optical axis, inf where nothing is
    weights: np.ndarray  # [S, S, 3] barycentric weights of the point met, zeros where nothing is


def rays(study: Study, view: int | str) -> tuple[np.ndarray, np.ndarray]:
    """The eye of a view, and the direction of the ray of every pixel ([S, S, 3]), scaled so
    that it advances by one along the optical axis."""
    eye, rot = study.camera(view)
    size, f = study.size, study.focal
    half = size / 2 - 0.5
    grid = np.indices((size, size))
    camera = np.stack([grid[1] - half, half - grid[0], np.full_like(grid[0], -f, dtype=float)], -1)
    return eye, (camera / f) @ rot.T


def cast(study: Study, view: int | str, positions: np.ndarray, triangles: np.ndarray) -> Hits:
    """The triangle, the depth and the point met by the ray of every pixel of a view."""
    import torch

    from ..rasterise import rasterise_view

    eye, rot = study.camera(view)
    size, f = study.size, study.focal
    seen = (positions - eye) @ rot
    z = -seen[:, 2]
    distance = float(np.linalg.norm(eye - np.asarray(study.settings["centre"])))
    kept = np.flatnonzero((z[triangles] > NEAR * distance).all(1))
    drawn = triangles[kept]
    safe = np.where(z > 0, z, 1.0)
    # Picture coordinates in 0..1, as the rasteriser takes them: x to the right, y downwards, the
    # centre of pixel (column, row) at ((column + 0.5) / size, (row + 0.5) / size).
    xy = np.stack([size / 2 + seen[:, 0] * f / safe, size / 2 - seen[:, 1] * f / safe], 1) / size
    face_map, _ = rasterise_view(
        torch.from_numpy(xy), torch.from_numpy(z), torch.from_numpy(drawn), size
    )
    found = face_map.numpy()
    rows, columns = np.nonzero(found >= 0)
    corners = positions[drawn[found[rows, columns]]]  # [N, 3, 3]
    _, directions = rays(study, view)
    d = directions[rows, columns]
    a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
    normal = np.cross(b - a, c - a)
    t = np.einsum("nk,nk->n", normal, a - eye) / np.einsum("nk,nk->n", normal, d)
    hit = eye + t[:, None] * d
    weights = _barycentric(hit, a, b, c)

    face = np.full((size, size), -1, dtype=np.int64)
    face[rows, columns] = kept[found[rows, columns]]
    depth = np.full((size, size), np.inf, dtype=np.float32)
    depth[rows, columns] = t
    weight_map = np.zeros((size, size, 3))
    weight_map[rows, columns] = weights
    return Hits(face=face, depth=depth, weights=weight_map)


def _barycentric(p: np.ndarray, a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """The weights of the corners a, b, c for points p in the planes of their triangles."""
    v0, v1, v2 = b - a, c - a, p - a
    d00 = np.einsum("nk,nk->n", v0, v0)
    d01 = np.einsum("nk,nk->n", v0, v1)
    d11 = np.einsum("nk,nk->n", v1, v1)
    d20 = np.einsum("nk,nk->n", v2, v0)
    d21 = np.einsum("nk,nk->n", v2, v1)
    denominator = np.where(np.abs(d00 * d11 - d01 * d01) > 0, d00 * d11 - d01 * d01, 1.0)
    v = (d11 * d20 - d01 * d21) / denominator
    w = (d00 * d21 - d01 * d20) / denominator
    return np.stack([1 - v - w, v, w], 1)


def grey_render(
    study: Study, view: int | str, hits: Hits, positions: np.ndarray, triangles: np.ndarray
) -> Any:
    """The soft grey shading the image model draws over: it reads the forms from it and keeps
    the silhouette. A Pillow RGB picture, white where nothing is."""
    eye, rot = study.camera(view)
    covered = hits.face >= 0
    corners = positions[triangles[hits.face[covered]]]
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    normals = np.zeros((study.size, study.size, 3))
    normals[covered] = normal / np.linalg.norm(normal, axis=1, keepdims=True)
    value = ndimage.gaussian_filter(np.maximum((normals @ rot) @ [0.18, 0.48, 0.86], 0), 1.6)
    pixels = np.where(np.isfinite(hits.depth), 95 + 80 * value, 255).astype("uint8")
    picture = Image.fromarray(pixels).convert("RGB")
    hide_below = study.settings["views"][str(view)].get("hide_below")
    if hide_below is not None:
        # Seen from above, the shoulders would be drawn as part of the head.
        _, directions = rays(study, view)
        with np.errstate(invalid="ignore"):
            height = eye[1] + directions[:, :, 1] * hits.depth
        picture.paste("white", mask=Image.fromarray(height < hide_below))
    return picture


def textured_render(study: Study, view: int | str, model: Any) -> Any:
    """The model with its texture from a view, nearest texel, white where nothing is: what the
    face detector reads. `model` is a decoded GLB (`glb.Decoded`)."""
    positions = np.asarray(model.positions, dtype=np.float64)
    hits = cast(study, view, positions, model.triangles)
    covered = hits.face >= 0
    corners = model.uvs[model.triangles[hits.face[covered]]].astype(np.float64)  # [N, 3, 2]
    uv = (corners * hits.weights[covered][:, :, None]).sum(1)
    texture = model.base_colour[..., :3]
    h, w = texture.shape[:2]
    # The decoded texture coordinates run downwards, as the rows of the picture.
    x = np.clip((uv[:, 0] % 1) * w, 0, w - 1).astype(int)
    y = np.clip((uv[:, 1] % 1) * h, 0, h - 1).astype(int)
    picture = np.full((study.size, study.size, 3), 255, dtype=np.uint8)
    picture[covered] = texture[y, x]
    return Image.fromarray(picture)
