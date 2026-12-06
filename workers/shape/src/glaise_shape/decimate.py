"""Quadric decimation with a silhouette check for meshes below the game preset."""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import Any

import numpy as np

from .rasterise import rasterise_mask

MIN_IOU = 0.93
VIEWS = 6
SIZE = 384


def _silhouettes(vertices: Any, faces: Any, centre: Any, scale: float) -> Iterator[Any]:
    import torch

    x, y, z = ((vertices - centre) * scale).T
    for view in range(VIEWS):
        angle = math.tau * view / VIEWS
        horizontal = x * math.cos(angle) + y * math.sin(angle)
        xy = torch.stack([horizontal, -z], dim=1) / 2 + 0.5
        yield rasterise_mask(xy, faces, SIZE)


def _weld(vertices: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree

    neighbours = cKDTree(vertices).query_pairs(1e-6, output_type="ndarray")
    if not len(neighbours):
        return vertices, faces
    a, b = neighbours.T
    graph = coo_matrix((np.ones(len(a)), (a, b)), shape=(len(vertices), len(vertices)))
    groups, labels = connected_components(graph, directed=False)
    merged = np.zeros((groups, 3), dtype=vertices.dtype)
    np.add.at(merged, labels, vertices)
    merged /= np.bincount(labels)[:, None]
    return merged, labels[faces]


def _clean_triangles(vertices: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Remove zero-area and duplicate faces, then compact the remaining vertex indices."""
    a, b, c = vertices[faces].transpose(1, 0, 2)
    faces = faces[np.any(np.cross(b - a, c - a) != 0, axis=1)]
    _, first = np.unique(np.sort(faces, axis=1), axis=0, return_index=True)
    faces = faces[np.sort(first)]  # preserve the first occurrence and its winding
    used, remapped = np.unique(faces.ravel(), return_inverse=True)
    return vertices[used], remapped.reshape(-1, 3).astype(np.int32)


def _quadric_reduce(
    vertices: np.ndarray, faces: np.ndarray, budget: int
) -> tuple[np.ndarray, np.ndarray]:
    from fast_simplification import simplify

    return simplify(vertices, faces, target_count=budget)


def decimate(vertices: Any, faces: Any, target: int) -> tuple[Any, Any, float]:
    """Try the requested budget, then twice and four times it if fine features disappear."""
    import torch

    if len(faces) <= target:
        return vertices, faces, 1.0
    low, high = vertices.amin(dim=0), vertices.amax(dim=0)
    centre, scale = (low + high) / 2, 1.8 / float((high - low).amax())
    reference = tuple(_silhouettes(vertices, faces, centre, scale))
    welded = _weld(vertices.cpu().numpy().astype(np.float64), faces.cpu().numpy())
    source_vertices, source_faces = _clean_triangles(*welded)
    device = vertices.device
    kept = vertices, faces, 1.0
    for budget in (target, 2 * target, 4 * target):
        reduced = source_vertices, source_faces
        if budget < len(source_faces):
            reduced = _quadric_reduce(source_vertices, source_faces, budget)
        pos, indices = _clean_triangles(*reduced)
        if not len(indices):
            continue  # keep trying if a collapse erased the entire mesh
        points = torch.as_tensor(pos, dtype=vertices.dtype, device=device)
        triangles = torch.as_tensor(indices, dtype=faces.dtype, device=device)
        masks = _silhouettes(points, triangles, centre, scale)
        overlap = (
            sum(
                int((a & b).sum()) / max(int((a | b).sum()), 1)
                for a, b in zip(reference, masks, strict=True)
            )
            / VIEWS
        )
        kept = points, triangles, overlap
        if overlap >= MIN_IOU:
            break
    return kept
