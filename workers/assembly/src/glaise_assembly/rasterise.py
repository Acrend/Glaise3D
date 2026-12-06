"""A mesh seen by an orthographic camera: which triangle is nearest at each pixel.

The same job as `rasterise_view` of the shape worker (`glaise_shape/rasterise.py`), written for
NumPy because this worker has no PyTorch. A Python loop over triangles is far too slow for a
model of 100,000 faces, so the work is done for many triangles at once: every (triangle, pixel)
pair inside the bounding box of a triangle is tested together, the pairs that fall inside are
sorted by pixel then depth, and the first of each pixel wins. The pairs come in batches, so the
scratch memory stays bounded whatever the mesh.
"""

from __future__ import annotations

import numpy as np

# Candidate (triangle, pixel) pairs examined at once. Each costs about 100 bytes of scratch
# memory, so a batch stays near 200 MB.
MAX_PAIRS = 1 << 21
# A pixel centre exactly on an edge shared by two triangles must belong to at least one of them,
# whatever the rounding: a weight this far below zero still counts as inside.
WEIGHT_TOLERANCE = 1e-9
# Bits of a 63-bit sort key that depth may use at most.
MAX_DEPTH_BITS = 30


def rasterise_view(
    xy: np.ndarray, depth: np.ndarray, faces: np.ndarray, size: int, max_pairs: int = MAX_PAIRS
) -> tuple[np.ndarray, np.ndarray]:
    """Return `(face, weights)` for a square picture of `size` pixels, nearest triangle first.

    `xy` is [V, 2], the place of each vertex in the picture in [0, 1] (x to the right, y
    downwards; what falls outside is not drawn) and `depth` is [V], how far each vertex is from
    the camera. `face` is [size, size], the triangle that is nearest at the centre of each pixel
    or -1; at equal depth the lower index wins. `weights` is [size, size, 3], the barycentric
    weights of that centre for the corners of its triangle (zeros where nothing is drawn).
    """
    faces = np.asarray(faces, dtype=np.int64)
    corners = np.asarray(xy, dtype=np.float64)[faces] * size  # [F, 3, 2], in pixels
    near, far = float(depth.min()), float(depth.max())
    pixel_bits = max(1, int(size * size - 1).bit_length())
    face_bits = max(1, int(len(faces) - 1).bit_length())
    depth_bits = min(MAX_DEPTH_BITS, 62 - pixel_bits - face_bits)
    levels = (depth.astype(np.float64) - near) / max(far - near, 1e-12) * ((1 << depth_bits) - 1)

    # Smallest key wins: the depth in the high bits, the triangle (the tie-break) in the low ones.
    nothing = np.iinfo(np.int64).max
    best = np.full(size * size, nothing, dtype=np.int64)
    triangle_mask = (1 << face_bits) - 1
    for triangle, pixel, level in _covered(corners, levels[faces], size, max_pairs):
        key = (pixel << (depth_bits + face_bits)) | (level << face_bits) | triangle
        key.sort()
        pixels = key >> (depth_bits + face_bits)
        first = np.ones(len(key), dtype=bool)
        first[1:] = pixels[1:] != pixels[:-1]
        won = pixels[first]
        value = key[first] & ((1 << (depth_bits + face_bits)) - 1)
        best[won] = np.minimum(best[won], value)

    drawn = best != nothing
    face_map = np.where(drawn, best & triangle_mask, -1).reshape(size, size)
    return face_map, _winner_weights(corners, face_map)


def _covered(corners: np.ndarray, corner_levels: np.ndarray, size: int, max_pairs: int):
    """Yield `(triangle, pixel, level)`: every pixel whose centre lies inside a triangle.

    `corners` is [F, 3, 2] in pixels and `corner_levels` [F, 3] the quantised depth of each
    corner. `pixel` is row * size + column and `level` the depth at the centre, rounded to an
    integer. All three are int64 arrays of one batch.
    """
    low = np.maximum(np.ceil(corners.min(axis=1) - 0.5), 0).astype(np.int64)
    high = np.minimum(np.floor(corners.max(axis=1) - 0.5), size - 1).astype(np.int64)
    width = np.maximum(high[:, 0] - low[:, 0] + 1, 0)
    count = width * np.maximum(high[:, 1] - low[:, 1] + 1, 0)

    # Triangles with no area have no inside, and would divide by zero below.
    area = _signed_area(corners)
    count[np.abs(area) <= 1e-12] = 0
    drawable = np.nonzero(count > 0)[0]
    if not len(drawable):
        return

    # Each weight, and the depth, is an affine function a * x + b * y + c of the pixel centre.
    # Working out the three coefficients once per triangle leaves a few multiplications per pair.
    a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
    safe = np.where(area == 0, 1.0, area)
    weight_a = _affine(b, c, safe)
    weight_b = _affine(c, a, safe)
    weights = np.concatenate([weight_a, weight_b], axis=1)  # [F, 6]
    levels = (
        corner_levels[:, 0:1] * weight_a
        + corner_levels[:, 1:2] * weight_b
        + corner_levels[:, 2:3] * (np.array([[0.0, 0.0, 1.0]]) - weight_a - weight_b)
    )  # [F, 3]

    ends = np.cumsum(count[drawable])
    start = 0
    while start < len(drawable):
        # As many triangles as fit in the budget of pairs, and at least one.
        done = int(ends[start - 1]) if start else 0
        stop = max(int(np.searchsorted(ends, done + max_pairs, side="right")), start + 1)
        chunk = drawable[start:stop]
        start = stop

        # One entry per candidate pair: the triangle, then the pixel inside its bounding box.
        pairs = count[chunk]
        triangle = np.repeat(chunk, pairs)
        first = np.cumsum(pairs) - pairs
        offset = np.arange(int(pairs.sum())) - np.repeat(first, pairs)
        column = low[triangle, 0] + offset % width[triangle]
        row = low[triangle, 1] + offset // width[triangle]
        x, y = column + 0.5, row + 0.5

        w = weights[triangle]
        wa = w[:, 0] * x + w[:, 1] * y + w[:, 2]
        wb = w[:, 3] * x + w[:, 4] * y + w[:, 5]
        wc = 1.0 - wa - wb
        inside = (wa >= -WEIGHT_TOLERANCE) & (wb >= -WEIGHT_TOLERANCE) & (wc >= -WEIGHT_TOLERANCE)
        triangle, x, y = triangle[inside], x[inside], y[inside]
        z = levels[triangle]
        level = np.rint(z[:, 0] * x + z[:, 1] * y + z[:, 2]).astype(np.int64)
        yield triangle, (row[inside] * size + column[inside]), level


def _affine(p: np.ndarray, q: np.ndarray, area: np.ndarray) -> np.ndarray:
    """The weight of the corner opposite the edge p -> q, as [F, 3] coefficients of x, y, 1.

    It is the signed area of the triangle (p, q, point) over the area of the whole triangle.
    """
    return np.stack(
        [
            -(q[:, 1] - p[:, 1]) / area,
            (q[:, 0] - p[:, 0]) / area,
            (p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0]) / area,
        ],
        axis=1,
    )


def _winner_weights(corners: np.ndarray, face_map: np.ndarray) -> np.ndarray:
    """The weights of each drawn pixel, computed again from the triangle that won it."""
    size = face_map.shape[0]
    rows, columns = np.nonzero(face_map >= 0)
    triangle = corners[face_map[rows, columns]]  # [N, 3, 2]
    x, y = columns + 0.5, rows + 0.5
    area = _signed_area(triangle)
    a, b, c = triangle[:, 0], triangle[:, 1], triangle[:, 2]
    weight_a = ((b[:, 0] - x) * (c[:, 1] - y) - (b[:, 1] - y) * (c[:, 0] - x)) / area
    weight_b = ((c[:, 0] - x) * (a[:, 1] - y) - (c[:, 1] - y) * (a[:, 0] - x)) / area
    exact = np.stack([weight_a, weight_b, 1.0 - weight_a - weight_b], axis=1)
    weights = np.zeros((size, size, 3), dtype=np.float32)
    weights[rows, columns] = np.maximum(exact, 0)  # a centre on an edge may come out as -1e-17
    return weights


def _signed_area(corners: np.ndarray) -> np.ndarray:
    """Twice the signed area of each triangle of `corners` ([N, 3, 2])."""
    edge_a = corners[:, 1] - corners[:, 0]
    edge_b = corners[:, 2] - corners[:, 0]
    return edge_a[:, 0] * edge_b[:, 1] - edge_a[:, 1] * edge_b[:, 0]
