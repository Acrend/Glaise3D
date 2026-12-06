"""Find the left-right symmetry plane of a mesh in glTF coordinates (+Y up)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np


def rotate_y(points: np.ndarray, angle: float) -> np.ndarray:
    c, s = math.cos(angle), math.sin(angle)
    x, y, z = points.T
    return np.stack([c * x + s * z, y, -s * x + c * z], axis=1)


def symmetry_yaw(points: np.ndarray) -> tuple[float, dict[str, float | bool]]:
    """Return the correcting yaw in radians and the scores of the symmetry search."""
    from scipy.spatial import cKDTree

    height = float(np.ptp(points[:, 1])) or 1.0
    cap = 0.10 * height

    def score(angle: float, sample: np.ndarray) -> float:
        turned = rotate_y(sample, angle)
        turned[:, 0] -= np.median(turned[:, 0])
        distances = cKDTree(turned).query(turned * np.array([-1, 1, 1]))[0]
        # A stray extremity should have little effect on the plane fitted to the whole shape.
        return float(np.minimum(distances, cap).mean() / height)

    # Feet and other supports break ties when the whole shape has competing symmetry planes.
    split = points[:, 1].min() + 0.45 * height
    low = points[points[:, 1] < split]
    parts = [points[:: max(1, len(points) // 8_000)], low[:: max(1, len(low) // 5_000)]]
    # The body and the head of a character are where it is most symmetric. Without them, what
    # hangs low decides alone: a fox generated with a tail on each side of its legs was turned
    # by 32 degrees, to the plane between its two tails.
    high = points[points[:, 1] >= split]
    body = high[:: max(1, len(high) // 5_000)]
    angles = np.radians(np.arange(-50, 50.1, 2.0))
    curves = [np.array([score(angle, part) for angle in angles]) for part in parts]
    medians = [float(np.median(curve)) or 1.0 for curve in curves]

    def penalty(angle: Any) -> Any:
        # Prefer the source orientation when two planes explain the model almost equally well.
        return 0.25 * (np.abs(angle) / (math.pi / 2)) ** 2

    # The prototype's measure, on the whole and the low part: it alone says whether the model
    # has a plane at all, and the scores reported are its own.
    measure = sum(curve / median for curve, median in zip(curves, medians, strict=True))
    measure = measure + penalty(angles)
    median_score = float(np.median(measure))

    def refine(coarse: np.ndarray, body_median: float | None) -> tuple[float, float]:
        """Search around the best coarse angle; return the angle and its measure there."""
        fine = float(angles[int(coarse.argmin())]) + np.radians(np.arange(-2, 2.01, 0.25))
        fine_measure = np.array(
            [
                sum(
                    score(angle, part) / median for part, median in zip(parts, medians, strict=True)
                )
                + penalty(angle)
                for angle in fine
            ]
        )
        fine_total = fine_measure
        if body_median is not None:
            fine_total = fine_measure + np.array(
                [score(angle, body) / body_median for angle in fine]
            )
        chosen = int(np.argmin(fine_total))
        return float(fine[chosen]), float(fine_measure[chosen])

    best, best_score = refine(measure, body_median=None)
    # A flat model has nothing above the split: the prototype's measure decides alone.
    if len(body):
        body_curve = np.array([score(angle, body) for angle in angles])
        body_median = float(np.median(body_curve)) or 1.0
        led, led_score = refine(measure + body_curve / body_median, body_median)
        # The upper part may only pick a plane that the prototype's measure also finds better than
        # a typical angle: a plane of the upper part alone must not turn the whole model.
        if led_score < median_score:
            best, best_score = led, led_score
    # A model without a preferred plane scores around 2 (one median from each curve).
    confident = bool(measure.min() <= 1.7)
    yaw = best if confident else 0.0
    return yaw, {
        "score": round(best_score, 3),
        "median_score": round(median_score, 3),
        "confident": confident,
    }


def straighten_mesh(
    positions: np.ndarray, normals: np.ndarray, faces: np.ndarray
) -> tuple[np.ndarray, np.ndarray, float]:
    """Turn and ground the mesh, returning positions, normals and the yaw in radians."""
    triangles = positions[faces]
    a = triangles[:, 1] - triangles[:, 0]
    b = triangles[:, 2] - triangles[:, 0]
    area = np.linalg.norm(np.cross(a, b), axis=1)
    if not len(positions) or not area.sum():
        return positions, normals, 0.0
    # Centroids drawn by area keep densely triangulated regions from dominating the search.
    picks = np.random.default_rng(0).choice(len(faces), 30_000, p=area / area.sum())
    sample = triangles[picks].mean(axis=1)
    yaw, scores = symmetry_yaw(sample)
    turned = rotate_y(positions, yaw)
    low, high = turned.min(axis=0), turned.max(axis=0)
    x, _, z = (low + high) / 2
    if scores["confident"]:
        x = np.median(rotate_y(sample, yaw)[:, 0])
    turned -= np.array([x, low[1], z], dtype=turned.dtype)
    return turned, rotate_y(normals, yaw), yaw
