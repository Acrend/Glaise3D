"""The yaw search and placement, on synthetic shapes with known symmetry."""

from __future__ import annotations

import math

import numpy as np
import pytest

from glaise_shape.straighten import rotate_y, straighten_mesh, symmetry_yaw


def asymmetric_in_depth(rng):
    y = rng.uniform(-1, 1, 1_100)
    x = rng.uniform(0.06, 0.45, len(y))
    z = 0.2 * y + 0.26 * np.abs(y) + rng.exponential(0.075, len(y))
    return np.vstack([np.column_stack([x, y, z]), np.column_stack([-x, y, z])])


@pytest.mark.parametrize(
    "turned, expected, score, median_score",
    [
        (0, 0.0, 0.0, 2.021),
        (13.25, -0.23125612588924868, 0.005, 2.024),
        (-31.5, 0.5497787143782138, 0.031, 2.032),
        (48, -0.8377580409572782, 0.071, 2.003),
        (57, -0.9075712110370514, 0.837, 1.984),
    ],
)
def test_yaw_matches_the_prototype_on_a_rotated_symmetric_cloud(
    turned, expected, score, median_score
):
    # Literals from the prototype's symmetry_yaw on these seeds with CPU SciPy.
    source = asymmetric_in_depth(np.random.default_rng(42))
    points = rotate_y(source, math.radians(turned)) + np.array([0.2, 0.3, -0.5])
    yaw, scores = symmetry_yaw(points)
    # The boundary can be refined by another two degrees after the coarse search stops at 50.
    assert math.degrees(yaw) == pytest.approx(np.clip(-turned, -52, 52), abs=0.25)
    assert yaw == pytest.approx(expected, abs=1e-14)
    assert scores == {"score": score, "median_score": median_score, "confident": True}


def test_a_rotationally_symmetric_cylinder_keeps_zero_yaw():
    rng = np.random.default_rng(42)
    asymmetric_in_depth(rng)  # advance the seed as in the prototype comparison
    rings = []
    for y in np.linspace(-1, 1, 12):
        angle = np.radians(np.arange(0, 360, 2) + rng.uniform(0.1, 1.9))
        rings.append(np.column_stack([np.cos(angle), np.full(len(angle), y), np.sin(angle)]))
    assert symmetry_yaw(np.vstack(rings)) == (
        0.0,
        {"score": 1.199, "median_score": 2.021, "confident": False},
    )


def test_straightening_samples_the_surface_and_rotates_normals_without_translating_them(
    monkeypatch,
):
    from glaise_shape import straighten

    angle = math.pi / 6
    positions = np.array([[2, 3, 10], [4, 3, 10], [2, 5, 10], [2, 4, 10]], dtype=np.float32)
    normals = np.tile([0, 0, 1], (4, 1)).astype(np.float32)
    faces = np.array([[0, 1, 2], [0, 1, 3]])

    def search(sample):
        centroids, counts = np.unique(sample, axis=0, return_counts=True)
        np.testing.assert_array_equal(centroids, positions[faces[::-1]].mean(axis=1))
        # The first face is twice the area of the other, so twice as many draws name it.
        assert counts.tolist() == [10_025, 19_975]
        return angle, {"confident": True}

    monkeypatch.setattr(straighten, "symmetry_yaw", search)
    placed, turned_normals, yaw = straighten_mesh(positions, normals, faces)
    assert yaw == angle
    assert placed[:, 1].min() == 0
    assert placed[:, 2].min() == pytest.approx(-placed[:, 2].max())
    expected_x = rotate_y(positions[faces[:1]].mean(axis=1), yaw)[0, 0]
    np.testing.assert_allclose(placed[:, 0], rotate_y(positions, yaw)[:, 0] - expected_x)
    np.testing.assert_allclose(turned_normals, np.tile([0.5, 0, math.sqrt(3) / 2], (4, 1)))
