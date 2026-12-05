"""The parts of the export that need no GPU and no mesh library."""

from __future__ import annotations

import io
import math

import numpy as np
import pytest
import torch
from PIL import Image

from glaise_shape import export
from glaise_shape.export import PRESETS, _png, _to_gltf_axes, smooth


def grid(n: int):
    """An n x n grid of vertices on the plane z = 0, two triangles per square."""
    points = [(i / n, j / n, 0.0) for j in range(n + 1) for i in range(n + 1)]
    faces = []
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            faces += [(a, a + 1, a + n + 2), (a, a + n + 2, a + n + 1)]
    return torch.tensor(points), torch.tensor(faces)


def sphere(rings: int = 12, segments: int = 24, noise: float = 0.0, seed: int = 0):
    """A latitude-longitude sphere of radius 1 (one vertex per pole), radii shaken by `noise`."""
    generator = torch.Generator().manual_seed(seed)
    points = [(0.0, 0.0, 1.0)]
    for ring in range(1, rings):
        phi = math.pi * ring / rings
        for segment in range(segments):
            theta = 2 * math.pi * segment / segments
            points.append(
                (
                    math.sin(phi) * math.cos(theta),
                    math.sin(phi) * math.sin(theta),
                    math.cos(phi),
                )
            )
    points.append((0.0, 0.0, -1.0))
    vertices = torch.tensor(points)
    vertices = vertices * (1 + noise * (torch.rand(len(points), 1, generator=generator) - 0.5))
    south = len(points) - 1

    def at(ring, segment):
        return 1 + (ring - 1) * segments + segment % segments

    faces = []
    for s in range(segments):
        faces.append((0, at(1, s), at(1, s + 1)))
        faces.append((south, at(rings - 1, s + 1), at(rings - 1, s)))
    for ring in range(1, rings - 1):
        for s in range(segments):
            a, b, c, d = at(ring, s), at(ring, s + 1), at(ring + 1, s + 1), at(ring + 1, s)
            faces += [(a, d, c), (a, c, b)]
    return vertices, torch.tensor(faces)


def radius_spread(vertices):
    return float(vertices.norm(dim=1).std())


def test_a_flat_grid_stays_flat():
    vertices, faces = grid(8)
    result = smooth(vertices, faces, passes=30)
    assert float(result[:, 2].abs().max()) == 0.0


def test_a_noisy_sphere_gets_smoother_and_keeps_its_size():
    vertices, faces = sphere(noise=0.2)
    result = smooth(vertices, faces, passes=30)
    assert radius_spread(result) < 0.5 * radius_spread(vertices)
    before, after = vertices.norm(dim=1).mean(), result.norm(dim=1).mean()
    assert abs(float(after / before) - 1) < 0.05  # smoothing alone would shrink it much more


def test_smoothing_keeps_the_shape_of_the_tensor_and_does_not_touch_the_input():
    vertices, faces = sphere(noise=0.1)
    kept = vertices.clone()
    result = smooth(vertices, faces, passes=3)
    assert result.shape == vertices.shape and result.dtype == vertices.dtype
    assert torch.equal(vertices, kept)
    assert torch.equal(smooth(vertices, faces, passes=0), vertices)  # no pass, no change


def test_a_clean_sphere_is_not_destroyed():
    vertices, faces = sphere(noise=0.0)
    result = smooth(vertices, faces, passes=30)
    radii = result.norm(dim=1)
    assert float(radii.min()) > 0.9 and float(radii.max()) < 1.1


def test_gltf_axes_are_x_z_minus_y_and_a_proper_rotation():
    vectors = torch.tensor([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0], [1.0, 2.0, 3.0]])
    mapped = _to_gltf_axes(vectors)
    assert mapped.tolist() == [[1, 0, 0], [0, 0, -1], [0, 1, 0], [1, 3, -2]]
    assert mapped.is_contiguous()
    a, b = torch.tensor([[1.0, 2.0, 3.0]]), torch.tensor([[-2.0, 0.5, 1.0]])
    assert torch.allclose(
        _to_gltf_axes(torch.linalg.cross(a, b)),
        torch.linalg.cross(_to_gltf_axes(a), _to_gltf_axes(b)),
    )  # handedness is kept: nothing is mirrored


def test_png_round_trips_through_pillow():
    image = torch.rand(5, 7, 3)
    with Image.open(io.BytesIO(_png(image))) as decoded:
        assert (decoded.format, decoded.mode, decoded.size) == ("PNG", "RGB", (7, 5))
        pixels = torch.from_numpy(np.asarray(decoded).copy()).long()
    assert torch.equal(pixels, (image * 255).round().long())


def test_png_clamps_values_outside_zero_one():
    image = torch.tensor([[[-1.0, 0.5, 2.0]]])
    with Image.open(io.BytesIO(_png(image))) as decoded:
        assert decoded.getpixel((0, 0)) == (0, 128, 255)


def test_presets_are_sane():
    assert set(PRESETS) == {"all_round", "game"}
    for preset in PRESETS.values():
        assert preset.faces > 0
        assert preset.texture_size & (preset.texture_size - 1) == 0  # a power of two
        assert preset.texture_size >= 1024
    assert PRESETS["all_round"].faces > PRESETS["game"].faces
    assert PRESETS["all_round"].texture_size > PRESETS["game"].texture_size
    assert PRESETS["all_round"].faces < export.INTERMEDIATE_FACES  # reduced in two steps
    with pytest.raises(AttributeError):
        PRESETS["game"].faces = 1  # frozen
