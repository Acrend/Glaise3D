"""Landmarks of a head read from its widths, slice by slice from the top: the skull, the neck,
the flare of the shoulders under it. They hold for a bald head as for a hair mannequin.

Ported from the prototype (`services/web/pieces.py`: `_cou`).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# Horizontal slices the height is cut into.
SLICES = 120


@dataclass
class NeckLandmarks:
    """Heights are in the mesh's own Y."""

    top: float
    neck: float  # the narrowest slice under the skull
    flare: float  # where it widens again under the neck (a bust, a collar)
    forehead_width: float  # width at the upper third of the head, above the ears
    neck_width: float
    height: float  # from the top to the neck


def neck_landmarks(vertices: np.ndarray, n: int = SLICES) -> NeckLandmarks:
    """Measure the width of each slice (1st to 99th percentile of X, slices with more than 20
    points), smooth over five slices, then walk down: the skull is the first slice that is the
    widest of the next eighth; the neck the first clear hollow under it (narrower than 0.8 of
    the skull and the narrowest of the next eighth: the jaw slopes gently, the neck rises again
    towards the shoulders); the flare the first slice 1.2 times wider than the neck."""
    low, high = float(vertices[:, 1].min()), float(vertices[:, 1].max())
    slice_of = ((high - vertices[:, 1]) / max(high - low, 1e-9) * n).astype(int)
    slice_of = np.clip(slice_of, 0, n - 1)
    order = np.argsort(slice_of, kind="stable")
    xs, cuts = vertices[order, 0], np.searchsorted(slice_of[order], np.arange(n + 1))
    widths = np.zeros(n)
    for i in range(n):
        part = xs[cuts[i] : cuts[i + 1]]
        if len(part) > 20:
            widths[i] = np.percentile(part, 99) - np.percentile(part, 1)
    smooth = np.convolve(np.pad(widths, 2, mode="edge"), np.ones(5) / 5, "valid")
    look = max(4, n // 8)
    skull = next(
        (i for i in range(3, n - look) if smooth[i] >= smooth[i : i + look].max() - 1e-9),
        int(np.argmax(smooth[: n // 2])),
    )
    neck = skull + int(np.argmin(smooth[skull:]))
    for i in range(skull + 2, n - 2):
        if (
            smooth[i] < 0.8 * smooth[skull]
            and smooth[i] <= smooth[i : min(n, i + look)].min() + 1e-9
        ):
            neck = i
            break
    flare = next((i for i in range(neck, n) if smooth[i] > 1.2 * smooth[neck]), n)

    def height_of(i: int) -> float:
        return high - (i + 0.5) / n * (high - low)

    third = max(1, round(0.30 * neck))
    return NeckLandmarks(
        top=high,
        neck=height_of(neck),
        flare=height_of(flare) if flare < n else low,
        forehead_width=float(smooth[max(0, third - 2) : third + 3].max()),
        neck_width=float(smooth[neck]),
        height=high - height_of(neck),
    )
