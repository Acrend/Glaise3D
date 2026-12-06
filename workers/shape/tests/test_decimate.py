"""The small-mesh decimation cleanup and silhouette guard, with a CPU reducer fake."""

from __future__ import annotations

import numpy as np
import pytest
from test_export import grid

from glaise_shape import decimate


def test_welding_and_cleanup_keep_the_original_winding():
    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1e-7, 0, 0], [2, 0, 0], [9, 9, 9]])
    faces = np.array([[0, 1, 2], [2, 1, 3], [0, 3, 1], [0, 1, 4]])
    clean_vertices, clean_faces = decimate._clean_triangles(*decimate._weld(vertices, faces))
    np.testing.assert_array_equal(clean_faces, [[0, 1, 2]])
    np.testing.assert_allclose(clean_vertices, [[5e-8, 0, 0], [1, 0, 0], [0, 1, 0]])


@pytest.mark.parametrize("accepted", [2, 3, None])
def test_decimation_doubles_the_budget_when_the_silhouette_is_lost(monkeypatch, accepted):
    vertices, faces = grid(4)
    vertices = vertices[:, [0, 2, 1]]  # the silhouette views look horizontally
    budgets = []

    def reduce(points, triangles, budget):
        budgets.append(budget)
        if len(budgets) == accepted:
            return points, triangles
        return points, triangles[: len(budgets)]  # most of the square has vanished

    monkeypatch.setattr(decimate, "_quadric_reduce", reduce)
    monkeypatch.setattr(decimate, "SIZE", 32)
    _, triangles, iou = decimate.decimate(vertices, faces, target=3)
    assert budgets == ([3, 6] if accepted == 2 else [3, 6, 12])
    if accepted:
        assert iou == 1 and len(triangles) == len(faces)
    else:
        assert iou < decimate.MIN_IOU and len(triangles) == 3
