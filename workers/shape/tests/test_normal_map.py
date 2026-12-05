"""The normal bake using CPU tensors and a fake closest-point query on a quad."""

from __future__ import annotations

import numpy as np
import pytest
import torch

from glaise_shape import normal_map
from glaise_shape.export import vertex_normals
from glaise_shape.rasterise import rasterise_uv


class QuadSurface:
    def __init__(self):
        self.batches = []

    def unsigned_distance(self, points, *, return_uvw):
        assert return_uvw
        self.batches.append(points.clone())
        # Supply the quad's barycentric coordinates at the same x and y. The normals in this
        # test are constant on the plane, so the distance and choice of point do not matter.
        x, y, _ = points.T
        second = y > x
        a = 1 - torch.maximum(x, y)
        b = torch.where(second, x, x - y)
        c = torch.where(second, y - x, y)
        return None, second.long(), torch.stack([c, b, a], dim=1)  # reversed winding


@pytest.mark.parametrize(
    "tilt, expected_normal, encoded",
    [
        ((0.0, 0.0), (0.0, 0.0, 1.0), (128, 128, 255)),
        (
            (-0.45, 0.60),
            (0.35999998450279236, 0.48000001907348633, 0.800000011920929),
            (173, 189, 230),
        ),
    ],
)
def test_baking_a_flat_or_tilted_reference_quad(monkeypatch, tilt, expected_normal, encoded):
    vertices = torch.tensor([[0.0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])
    uvs = vertices[:, :2].contiguous()
    faces = torch.tensor([[0, 1, 2], [0, 2, 3]])
    high = vertices.clone()
    high[:, 2] = high[:, 0] * tilt[0] + high[:, 1] * tilt[1]
    # The reference's winding is flipped, so the bake has to align the hemispheres.
    high_faces = faces.flip(1)
    surface = QuadSurface()
    reference = normal_map.Reference(surface, high_faces, vertex_normals(high, high_faces))
    low = vertex_normals(vertices, faces)
    face_map, weights = rasterise_uv(uvs, faces, size=4)
    monkeypatch.setattr(normal_map, "TEXEL_BATCH", 5)
    pixels = normal_map.bake(reference, vertices, faces, low, uvs, face_map, weights)
    np.testing.assert_array_equal(pixels, np.broadcast_to(encoded, (4, 4, 3)))
    assert [len(batch) for batch in surface.batches] == [5, 5, 5, 1]

    # Literal tangent-space vectors from export_glb's CPU math before quantisation.
    tangent, bitangent = normal_map.face_basis(vertices, faces, uvs)
    projected, _ = normal_map.tangent_space(reference.normals[:2], low[:2], tangent, bitangent)
    torch.testing.assert_close(projected, torch.tensor([expected_normal] * 2))
