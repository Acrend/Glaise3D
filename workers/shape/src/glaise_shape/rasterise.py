"""Drawing a mesh into its own texture, or as a camera sees it: which triangle covers each texel.

Baking a texture needs one thing from a rasteriser: for every texel of the UV layout, the triangle
that covers it and the position of the texel's centre inside that triangle. TRELLIS.2 asks
nvdiffrast for it, whose licence forbids commercial use. In UV space the problem is much simpler
than drawing a scene: there is no camera and no depth, because the charts of a UV layout do not
overlap. So it is done here with PyTorch alone, on whatever device the tensors live on (the GPU in
the worker, the CPU in the unit tests). A picture of the model for the review (`views.py`) needs
one thing more, the triangle nearest to the camera where several overlap: `rasterise_view`.

Conventions: `uv` is in [0, 1]; texel (row, column) has its centre at
u = (column + 0.5) / size, v = (row + 0.5) / size. Row 0 is v = 0, which is also where glTF puts
the first row of an image, so no flip is needed anywhere.

A shape worker that has nvdiffrast, compiled in (ADR 0039) or downloaded (ADR 0057), can hand
the three drawings to it for one job: `drawing_with` chooses, and everything that draws goes
through this module, so nothing else knows which rasteriser answered.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from . import nvdiff

# The rasterisers a job may ask for. The worker's own is always there; nvdiffrast once it is
# compiled in or downloaded, which can happen while the worker runs.
OWN = "glaise"
NVDIFFRAST = "nvdiffrast"
OFFERED = (OWN, NVDIFFRAST)

_engine: ContextVar[str] = ContextVar("rasteriser", default=OWN)


class NotInstalled(Exception):
    """The rasteriser asked for is not in this image."""


def installed() -> tuple[str, ...]:
    """The rasterisers this worker can draw with now, the default first."""
    return (OWN, NVDIFFRAST) if nvdiff.installed() else (OWN,)


def engine() -> str:
    """The rasteriser that draws now."""
    return _engine.get()


@contextmanager
def drawing_with(name: str) -> Iterator[None]:
    """Draw with the rasteriser `name` inside the block, then with the one before it."""
    if name not in installed():
        raise NotInstalled(f"The rasteriser {name!r} is not on this machine.")
    token = _engine.set(name)
    try:
        yield
    finally:
        _engine.reset(token)


# Candidate (triangle, texel) pairs examined at once. Each costs about 50 bytes of scratch memory,
# so this is well under a gigabyte, whatever the mesh and the texture size.
MAX_PAIRS = 1 << 23
# A texel centre exactly on an edge shared by two triangles must belong to at least one of them,
# whatever the rounding: a weight this far below zero still counts as inside.
WEIGHT_TOLERANCE = 1e-9


def rasterise_uv(uv: Any, faces: Any, size: int, max_pairs: int = MAX_PAIRS) -> tuple[Any, Any]:
    """Return `(face, weights)` for a square texture of `size` texels.

    `uv` is [V, 2] floats and `faces` [F, 3] integers. `face` is [size, size], the index of the
    triangle covering each texel or -1; `weights` is [size, size, 3], the barycentric weights of
    the texel's centre for the three corners of that triangle (zeros where nothing is drawn).
    Where two triangles claim a texel (along a shared edge), the higher index wins, so the result
    does not depend on the order in which the device happens to write.
    """
    import torch

    if engine() == NVDIFFRAST:
        return nvdiff.rasterise_uv(uv, faces, size)
    faces = faces.long()
    corners = uv.double()[faces] * size  # [F, 3, 2] in texel units: x is the column, y the row
    face_map = torch.full((size * size,), -1, dtype=torch.long, device=uv.device)
    for triangle, texel, _ in _covering_pairs(corners, size, max_pairs):
        face_map.scatter_reduce_(0, texel, triangle, reduce="amax", include_self=True)
    face_map = face_map.reshape(size, size)
    return face_map, _winner_weights(corners, face_map)


def rasterise_mask(xy: Any, faces: Any, size: int, max_pairs: int = MAX_PAIRS) -> Any:
    """The silhouette of a projected mesh. Depth and triangle order do not affect coverage."""
    import torch

    if engine() == NVDIFFRAST:
        return nvdiff.rasterise_mask(xy, faces, size)
    corners = xy.double()[faces.long()] * size
    mask = torch.zeros(size * size, dtype=torch.bool, device=xy.device)
    for _, pixels, _ in _covering_pairs(corners, size, max_pairs):
        mask.index_fill_(0, pixels, True)
    return mask.reshape(size, size)


# The depths of a view are told apart on this many levels between the nearest and the farthest
# vertex: a millionth of the depth of the model, far finer than a pixel.
DEPTH_LEVELS = 1 << 30


def rasterise_view(
    xy: Any, depth: Any, faces: Any, size: int, max_pairs: int = MAX_PAIRS
) -> tuple[Any, Any]:
    """Return `(face, weights)` for a square picture of `size` pixels, nearest triangle first.

    The same as `rasterise_uv` for a mesh seen from a camera: `xy` is [V, 2], the place of each
    vertex in the picture, in [0, 1] (x to the right, y downwards; what falls outside is not
    drawn), and `depth` is [V], how far each vertex is from the camera. Where several triangles
    cover a pixel, the one that is nearest at the centre of the pixel wins; at equal depth the
    lower index wins.
    """
    import torch

    if engine() == NVDIFFRAST:
        return nvdiff.rasterise_view(xy, depth, faces, size)
    faces = faces.long()
    corners = xy.double()[faces] * size
    nearest, farthest = depth.min().double(), depth.max().double()
    levels = (depth.double() - nearest) / (farthest - nearest).clamp(min=1e-12) * (DEPTH_LEVELS - 1)
    corner_levels = levels[faces]  # [F, 3]

    # One number per candidate holds the depth and the triangle, depth first: the smallest of
    # them at a pixel is the nearest triangle, found in one pass and whatever the writing order.
    nothing = torch.iinfo(torch.long).max
    best = torch.full((size * size,), nothing, dtype=torch.long, device=xy.device)
    for triangle, pixel, weights in _covering_pairs(corners, size, max_pairs):
        level = (weights.clamp(min=0) * corner_levels[triangle]).sum(dim=1).round().long()
        best.scatter_reduce_(0, pixel, (level << 32) | triangle, reduce="amin", include_self=True)
    face_map = torch.where(best == nothing, torch.full_like(best, -1), best & 0xFFFFFFFF)
    face_map = face_map.reshape(size, size)
    return face_map, _winner_weights(corners, face_map)


def _covering_pairs(corners: Any, size: int, max_pairs: int) -> Any:
    """Yield `(triangle, texel, weights)`: every texel whose centre lies inside a triangle.

    `corners` is [F, 3, 2] in texel units. The pairs come in batches of `max_pairs` candidates
    at most: `triangle` and `texel` (row * size + column) are [N], `weights` [N, 3].
    """
    import torch

    device = corners.device
    # The texels whose centres can lie inside each triangle: its bounding box, clipped.
    low = torch.ceil(corners.min(dim=1).values - 0.5).clamp(min=0).long()
    high = torch.floor(corners.max(dim=1).values - 0.5).clamp(max=size - 1).long()
    width = (high[:, 0] - low[:, 0] + 1).clamp(min=0)
    count = width * (high[:, 1] - low[:, 1] + 1).clamp(min=0)

    # Triangles with no area have no inside, and would divide by zero below.
    area = _signed_area(corners)
    count = torch.where(area.abs() > 1e-12, count, torch.zeros_like(count))

    drawable = torch.nonzero(count > 0).squeeze(1)
    ends = torch.cumsum(count[drawable], dim=0)
    start = 0
    while start < len(drawable):
        # As many triangles as fit in the budget of pairs, and at least one.
        done = int(ends[start - 1]) if start else 0
        stop = int(torch.searchsorted(ends, done + max_pairs, right=True))
        stop = max(stop, start + 1)
        chunk = drawable[start:stop]
        start = stop

        # One row per candidate pair: the triangle, then the texel inside its bounding box.
        pairs = count[chunk]
        triangle = torch.repeat_interleave(chunk, pairs)
        first = torch.cumsum(pairs, dim=0) - pairs
        offset = torch.arange(int(pairs.sum()), device=device) - torch.repeat_interleave(
            first, pairs
        )
        column = low[triangle, 0] + offset % width[triangle]
        row = low[triangle, 1] + offset // width[triangle]

        weights = _weights(corners[triangle], area[triangle], column, row)
        inside = (weights >= -WEIGHT_TOLERANCE).all(dim=1)
        yield triangle[inside], (row * size + column)[inside], weights[inside]


def _winner_weights(corners: Any, face_map: Any) -> Any:
    """The weights of each drawn texel, computed again from the triangle that won it."""
    import torch

    size = face_map.shape[0]
    covered = torch.nonzero(face_map >= 0)
    winner = face_map[covered[:, 0], covered[:, 1]]
    weight_map = torch.zeros((size, size, 3), dtype=torch.float32, device=face_map.device)
    exact = _weights(corners[winner], _signed_area(corners[winner]), covered[:, 1], covered[:, 0])
    exact = exact.clamp(min=0)  # a centre on an edge may come out as minus almost nothing
    weight_map[covered[:, 0], covered[:, 1]] = exact.float()
    return weight_map


def _signed_area(corners: Any) -> Any:
    """Twice the signed area of each triangle of `corners` ([N, 3, 2])."""
    edge_a = corners[:, 1] - corners[:, 0]
    edge_b = corners[:, 2] - corners[:, 0]
    return edge_a[:, 0] * edge_b[:, 1] - edge_a[:, 1] * edge_b[:, 0]


def _weights(corners: Any, area: Any, column: Any, row: Any) -> Any:
    """Barycentric weights of texel centres, one row per (triangle, texel) pair."""
    import torch

    x = column.double() + 0.5
    y = row.double() + 0.5
    a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
    # The weight of a corner is the signed area of the triangle the point makes with the
    # opposite edge, over the area of the whole triangle.
    weight_a = ((b[:, 0] - x) * (c[:, 1] - y) - (b[:, 1] - y) * (c[:, 0] - x)) / area
    weight_b = ((c[:, 0] - x) * (a[:, 1] - y) - (c[:, 1] - y) * (a[:, 0] - x)) / area
    return torch.stack([weight_a, weight_b, 1.0 - weight_a - weight_b], dim=1)


def interpolate(values: Any, faces: Any, face_map: Any, weight_map: Any) -> Any:
    """The value of a per-vertex attribute ([V, C]) at every covered texel: [N, C].

    The texels are those where `face_map >= 0`, in row-major order (the order of
    `tensor[face_map >= 0]`).
    """
    covered = face_map >= 0
    corners = values[faces.long()[face_map[covered]]]  # [N, 3, C]
    return (corners * weight_map[covered].unsqueeze(-1)).sum(dim=1)


def spread(texture: Any, covered: Any, texels: int) -> Any:
    """Extend the painted texels of a texture outwards by `texels`, then fill what is left.

    A renderer reads a little beyond the edge of a chart (bilinear filtering, and much more in the
    smaller mipmap levels). Texels that no triangle covers must therefore carry the colours of
    their neighbours, or dark seams appear on the model. Each pass gives an empty texel the mean
    of its painted neighbours. What is still empty afterwards, far from any chart, takes the mean
    colour of the texture: it is never displayed, but it compresses well and keeps the smallest
    mipmap levels neutral.

    `texture` is [H, W, C] floats, `covered` [H, W] booleans. Returns a new texture.
    """
    import torch
    import torch.nn.functional as F

    if not bool(covered.any()):
        return texture.clone()
    image = (texture * covered.unsqueeze(-1)).permute(2, 0, 1).unsqueeze(0)  # [1, C, H, W]
    mask = covered.float().unsqueeze(0).unsqueeze(0)  # [1, 1, H, W]
    mean = image.sum(dim=(2, 3), keepdim=True) / mask.sum()
    for _ in range(texels):
        # Sums over each texel's 3 x 3 neighbourhood: of the colours, and of how many are painted.
        total = F.avg_pool2d(image, 3, stride=1, padding=1, divisor_override=1)
        painted = F.avg_pool2d(mask, 3, stride=1, padding=1, divisor_override=1)
        reached = (mask == 0) & (painted > 0)
        image = torch.where(reached, total / painted.clamp(min=1), image)
        mask = torch.where(reached, torch.ones_like(mask), mask)
    image = torch.where(mask > 0, image, mean)
    return image.squeeze(0).permute(1, 2, 0)
