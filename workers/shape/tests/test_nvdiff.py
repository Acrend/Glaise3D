"""The nvdiffrast adapter against a stand-in that follows nvdiffrast's documented conventions.

nvdiffrast itself needs a GPU and is not in the test environment. The stand-in below draws with
the worker's own rasteriser and answers the way nvdiffrast does: clip space from -1 to 1, the
first row at y = -1, triangles numbered from 1, the weights of the first and second corners. The
adapter was compared with the real one on a GPU (the hardware page of the documentation); what
these tests check is the translation.
"""

from __future__ import annotations

import sys
import types

import pytest
import torch

from glaise_shape import nvdiff, rasterise


class StandIn(types.ModuleType):
    """`nvdiffrast.torch`, as far as the adapter uses it."""

    def __init__(self) -> None:
        super().__init__("nvdiffrast.torch")
        self.contexts = 0

    def RasterizeCudaContext(self) -> object:  # nvdiffrast's own name
        self.contexts += 1
        return object()

    def rasterize(self, context, clip, faces, resolution):
        assert clip.dim() == 3 and clip.shape[0] == 1 and clip.shape[2] == 4
        assert faces.dtype == torch.int32 and resolution[0] == resolution[1]
        points = clip[0]
        assert bool((points[:, 3] == 1).all()) and float(points[:, 2].abs().max()) <= 1
        xy = (points[:, :2] + 1) / 2
        with rasterise.drawing_with(rasterise.OWN):  # the stand-in must not call itself
            face, weights = rasterise.rasterise_view(xy, points[:, 2], faces, resolution[0])
        drawn = torch.cat(
            [weights[..., :2], torch.zeros_like(weights[..., :1]), (face + 1).unsqueeze(-1)],
            dim=-1,
        )
        return drawn.unsqueeze(0), None


@pytest.fixture
def stand_in(monkeypatch):
    module = StandIn()
    package = types.ModuleType("nvdiffrast")
    package.torch = module
    monkeypatch.setitem(sys.modules, "nvdiffrast", package)
    monkeypatch.setitem(sys.modules, "nvdiffrast.torch", module)
    monkeypatch.setattr(nvdiff, "_context", None)
    monkeypatch.setattr(nvdiff, "installed", lambda: True)
    return module


def scattered_triangles(count: int, seed: int = 0):
    generator = torch.Generator().manual_seed(seed)
    corners = torch.rand(count, 1, 2, generator=generator) * 0.8
    corners = corners + torch.rand(count, 3, 2, generator=generator) * 0.2
    depth = torch.rand(count * 3, generator=generator)
    return corners.reshape(-1, 2), depth, torch.arange(count * 3).reshape(count, 3)


def test_a_uv_layout_is_drawn_as_the_own_rasteriser_draws_it(stand_in):
    uv, _, faces = scattered_triangles(40)
    # Charts of a layout do not overlap: one triangle at a time, so that neither rasteriser has
    # to choose between two.
    for triangle in faces[:10]:
        with rasterise.drawing_with(rasterise.NVDIFFRAST):
            face, weights = rasterise.rasterise_uv(uv, triangle[None], 64)
        own_face, own_weights = rasterise.rasterise_uv(uv, triangle[None], 64)
        assert int((face >= 0).sum()) > 0
        assert torch.equal(face, own_face)
        assert torch.allclose(weights, own_weights, atol=1e-5)
    assert stand_in.contexts == 1


def test_a_view_keeps_the_nearest_triangle(stand_in):
    xy, depth, faces = scattered_triangles(60, seed=1)
    face, weights = nvdiff.rasterise_view(xy, depth, faces, 96)
    own_face, own_weights = rasterise.rasterise_view(xy, depth, faces, 96)
    assert torch.equal(face, own_face)
    assert torch.allclose(weights, own_weights, atol=1e-5)
    assert bool((weights[face < 0] == 0).all())
    covered = weights[face >= 0]
    assert torch.allclose(covered.sum(dim=-1), torch.ones(len(covered)), atol=1e-5)


def test_a_silhouette_is_what_any_triangle_covers(stand_in):
    xy, _, faces = scattered_triangles(30, seed=2)
    assert torch.equal(
        nvdiff.rasterise_mask(xy, faces, 80), rasterise.rasterise_mask(xy, faces, 80)
    )


def test_one_context_serves_every_drawing(stand_in):
    xy, depth, faces = scattered_triangles(5)
    nvdiff.rasterise_view(xy, depth, faces, 16)
    nvdiff.rasterise_mask(xy, faces, 16)
    assert stand_in.contexts == 1


def test_the_engine_is_chosen_for_a_stretch_of_code(stand_in):
    xy, depth, faces = scattered_triangles(5)
    assert rasterise.engine() == rasterise.OWN
    with rasterise.drawing_with(rasterise.NVDIFFRAST):
        assert rasterise.engine() == rasterise.NVDIFFRAST
        rasterise.rasterise_view(xy, depth, faces, 16)
        assert stand_in.contexts == 1
    assert rasterise.engine() == rasterise.OWN
    rasterise.rasterise_view(xy, depth, faces, 16)
    assert stand_in.contexts == 1


def test_an_engine_that_is_not_installed_is_refused(monkeypatch):
    monkeypatch.setattr(nvdiff, "installed", lambda: False)
    with pytest.raises(rasterise.NotInstalled), rasterise.drawing_with(rasterise.NVDIFFRAST):
        pass
