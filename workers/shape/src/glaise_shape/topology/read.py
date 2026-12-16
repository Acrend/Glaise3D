"""Read one drawing as cells and put its crossings on the dense model."""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image

from .cells import extract
from .study import Study, StudyError


def read_cells(
    study: Study, view: int, role: str
) -> tuple[np.ndarray, list[list[int]], dict[str, Any]]:
    """The vertices and the polygons of the cells of a drawing that face its camera, and what
    the reading kept and skipped."""
    limits = study.settings["read"]
    depth = study.depth(view)
    with Image.open(study.drawing_path(role, view)) as drawing:
        points, faces, skipped, count = extract(drawing, np.isfinite(depth))
    if not faces:
        raise StudyError(
            "read", f"no cell could be read in the drawing ({count} areas between strokes)", view
        )
    x, y = points.astype(int).T
    v = study.lift(view, points, depth[y, x])
    eye, _ = study.camera(view)
    kept = []
    for p in faces:
        a = v[p]
        if not np.isfinite(a).all() or a[:, 1].max() < limits["floor"]:
            continue
        d = a - a.mean(0)
        normal = np.cross(d, np.roll(d, -1, axis=0)).sum(0)
        sight = eye - a.mean(0)
        cos = normal @ sight / (np.linalg.norm(normal) * np.linalg.norm(sight) + 1e-16)
        # A cell seen edge-on, or one that jumps from the nose to the cheek behind, is not the
        # drawn one.
        longest = np.linalg.norm(d - np.roll(d, 1, axis=0), axis=1).max()
        if abs(cos) < limits["min_cos"] or longest > limits["max_edge"]:
            continue
        kept.append(p if cos > 0 else p[::-1])
    if not kept:
        raise StudyError(
            "read", "every cell of the drawing is edge-on or crosses a depth jump", view
        )
    used = sorted({j for p in kept for j in p})
    index = {j: k for k, j in enumerate(used)}
    return (
        v[used],
        [[index[j] for j in p] for p in kept],
        {"cells": count, "kept": len(kept), **skipped},
    )
