"""Depth maps of point clouds, their relief, and the sliding of one silhouette over another.

The tools of the fit on the one-block model (`block_fit.py`). Ported from the prototype
(`services/web/pieces.py`: `_resize`, `_splat`, `_bouche`, `_box`, `_relief`, `_fit_sil`).
"""

from __future__ import annotations

from collections.abc import Iterable

import numpy as np
from PIL import Image


def resize(values: np.ndarray, width: int, height: int) -> np.ndarray:
    """A 2D array of floats resized bilinearly (NaN spreads to its neighbours)."""
    image = Image.fromarray(values.astype(np.float32))
    return np.asarray(image.resize((width, height), Image.Resampling.BILINEAR), dtype=np.float64)


def splat(
    u: np.ndarray,
    v: np.ndarray,
    depth: np.ndarray,
    scale: float,
    u0: float,
    v1: float,
    width: int,
    height: int,
) -> np.ndarray:
    """A depth map without perspective: `u` to the right from `u0`, `v` up from `v1` at the top
    row, `depth` towards the camera; the nearest point wins. NaN where no point fell."""
    px, py = np.round((u - u0) * scale).astype(int), np.round((v1 - v) * scale).astype(int)
    inside = (px >= 0) & (px < width) & (py >= 0) & (py < height)
    px, py, depth = px[inside], py[inside], depth[inside]
    order = np.argsort(depth, kind="stable")
    out = np.full((height, width), np.nan)
    out[py[order], px[order]] = depth[order]
    return out


def close_holes(depth: np.ndarray, passes: int = 1) -> np.ndarray:
    """The nearest of the nine neighbours, `passes` times: closes the pixels where no point of the
    front fell and the back of the model showed through (a huge noise for the relief)."""
    for _ in range(passes):
        nearest = depth.copy()
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            nearest = np.fmax(nearest, np.roll(depth, (dy, dx), (0, 1)))
        depth = nearest
    return depth


def box_sum(values: np.ndarray, radius: int) -> np.ndarray:
    """The sum over a square of side 2 * radius + 1 around each pixel (summed-area table)."""
    r = radius
    c = np.cumsum(np.cumsum(np.pad(values, ((r + 1, r), (r + 1, r))), 0), 1)
    return (
        c[2 * r + 1 :, 2 * r + 1 :]
        - c[: -2 * r - 1, 2 * r + 1 :]
        - c[2 * r + 1 :, : -2 * r - 1]
        + c[: -2 * r - 1, : -2 * r - 1]
    )


def relief(depth: np.ndarray, radius: int) -> tuple[np.ndarray, np.ndarray]:
    """High-pass of a depth map: what stands out of the mean shape (nose, brows, lips, chin).
    Returns the relief (0 where there is no depth) and where there is depth."""
    known = np.isfinite(depth)
    mean = box_sum(np.where(known, depth, 0.0), radius) / np.maximum(
        box_sum(known.astype(np.float64), radius), 1.0
    )
    return np.where(known, depth - mean, 0.0), known


def fit_silhouette(
    template: np.ndarray, target: np.ndarray, zone: np.ndarray, scales: Iterable[float]
) -> tuple[float, float, int, int] | None:
    """Slide a silhouette over a target at several sizes; the overlap (intersection over union)
    counts inside `zone` only.

    Returns (overlap, enlargement, x, y): the top-left corner of the enlarged template, in pixels
    of the target. The target is padded by a quarter of its height on every side.
    """
    pad = target.shape[0] // 4
    shape = (target.shape[0] + 2 * pad, target.shape[1] + 2 * pad)
    padded_target, padded_zone = np.zeros(shape), np.zeros(shape)
    inner = (slice(pad, pad + target.shape[0]), slice(pad, pad + target.shape[1]))
    padded_target[inner] = target * zone
    padded_zone[inner] = zone
    target_spectrum, zone_spectrum = np.fft.rfft2(padded_target), np.fft.rfft2(padded_zone)
    area = float(padded_target.sum())
    best = None
    for s in scales:
        h, w = round(template.shape[0] * s), round(template.shape[1] * s)
        if h > shape[0] or w > shape[1] or h < 8:
            continue
        spectrum = np.conj(np.fft.rfft2(resize(template, w, h), s=shape))
        window = (slice(0, shape[0] - h + 1), slice(0, shape[1] - w + 1))
        inter = np.fft.irfft2(target_spectrum * spectrum, s=shape)[window]
        mine = np.fft.irfft2(zone_spectrum * spectrum, s=shape)[window]
        iou = inter / np.maximum(mine + area - inter, 1.0)
        y, x = np.unravel_index(int(np.argmax(iou)), iou.shape)
        if best is None or iou[y, x] > best[0]:
            best = (float(iou[y, x]), h / template.shape[0], int(x) - pad, int(y) - pad)
    return best
