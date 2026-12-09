"""The parts of the export that need no GPU and no mesh library."""

from __future__ import annotations

import io
import math
import sys
from types import SimpleNamespace

import numpy as np
import pytest
import torch
from PIL import Image
from test_glb import parse
from test_normal_map import QuadSurface

from glaise_shape import export
from glaise_shape.export import PRESETS, _png, _to_gltf_axes, decide_metal, sharpen, smooth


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


def small_pictures(monkeypatch):
    """Pictures of 64 x 64 pixels for the search for hidden walls, which the export still runs.

    It takes 160 pictures of at least 2048 x 2048 pixels, sized for 1.5 million triangles: 30 to
    40 s on a CPU for each export of these tests. At 64 x 64 every triangle of their flat meshes
    is still seen, and kept.
    """
    monkeypatch.setattr(export.hidden, "view_size", lambda _face_count: 64)


@pytest.mark.parametrize("enabled", [False, True])
def test_export_writes_actual_counts_and_the_optional_bake_and_yaw(monkeypatch, enabled):
    vertices = torch.tensor([[0.0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])
    faces = torch.tensor([[0, 1, 2], [0, 2, 3]], dtype=torch.int32)
    budgets, surfaces = [], []

    class Mesh:
        def init(self, points, triangles):
            self.points, self.triangles = points, triangles

        def read(self):
            return self.points, self.triangles

        def simplify(self, target):
            budgets.append(target)

        def fill_holes(self, **_):
            pass

        def remove_duplicate_faces(self):
            pass

        def repair_non_manifold_edges(self):
            pass

        def remove_small_connected_components(self, _):
            pass

        def get_connected_components(self):
            pass

        def read_connected_components(self):
            return 1, torch.zeros(len(self.triangles), dtype=torch.int32)

        def remove_unreferenced_vertices(self):
            pass

        def uv_unwrap(self, **_):
            return self.points, self.triangles, vertices[:, :2].contiguous()

    def surface(*_):
        result = QuadSurface()
        surfaces.append(result)
        return result

    def reduce(points, triangles, target):
        assert target == 2_000
        return points, triangles, 0.96

    def straighten(points, normals, triangles):
        assert enabled
        return points + np.array([3, 0, 0], dtype=points.dtype), normals, math.radians(12.25)

    def board(points, *_):
        assert float(points[:, 0].min()) == (3.0 if enabled else 0.0)
        return b"preview"

    mesh_library = SimpleNamespace(
        CuMesh=Mesh,
        cuBVH=surface,
        remeshing=SimpleNamespace(remesh_narrow_band_dc=lambda *geometry, **_: geometry),
    )
    monkeypatch.setitem(sys.modules, "cumesh", mesh_library)
    monkeypatch.setattr(torch.Tensor, "cuda", lambda tensor: tensor)
    monkeypatch.setattr(export, "decimate", reduce)
    monkeypatch.setattr(export, "_sample_volume", lambda _, __, points: torch.ones(len(points), 5))
    monkeypatch.setattr(export, "straighten_mesh", straighten)
    monkeypatch.setattr(export.views, "board", board)
    small_pictures(monkeypatch)
    mesh = SimpleNamespace(
        vertices=vertices,
        faces=faces,
        layout={"base_color": slice(3), "metallic": slice(3, 4), "roughness": slice(4, 5)},
    )
    settings = export.Preset(faces=2_000, texture_size=4, normal_map=enabled, straighten=enabled)
    result = export.export_glb(mesh, 512, settings, lambda *_: None)
    document, _ = parse(result.glb)
    assert budgets == [1_500_000, 150_000]
    assert len(surfaces) == (2 if enabled else 1) and all(s.batches for s in surfaces)
    assert ("normalTexture" in document["materials"][0]) == enabled
    assert result.facts["requested_face_count"] == 2_000
    assert result.facts["face_count"] == document["accessors"][3]["count"] // 3 == 2
    assert result.facts["decimation_silhouette_iou"] == 0.96
    assert result.facts["yaw_degrees"] == (12.2 if enabled else 0.0)
    assert result.facts["reprojection"] == {"accepted": False, "skipped": "no_cut_out"}
    assert result.views == b"preview"


def fake_mesh_library(monkeypatch, vertices):
    """CuMesh and the volume replaced by fakes that keep the mesh as it is."""

    class Mesh:
        def init(self, points, triangles):
            self.points, self.triangles = points, triangles

        def read(self):
            return self.points, self.triangles

        def simplify(self, target):
            pass

        def uv_unwrap(self, **_):
            return self.points, self.triangles, vertices[:, :2].contiguous()

        def read_connected_components(self):
            return 1, torch.zeros(len(self.triangles), dtype=torch.int32)

        def __getattr__(self, name):  # the cleaning steps
            return lambda *_, **__: None

    mesh_library = SimpleNamespace(
        CuMesh=Mesh,
        cuBVH=lambda *_: QuadSurface(),
        remeshing=SimpleNamespace(remesh_narrow_band_dc=lambda *geometry, **_: geometry),
    )
    monkeypatch.setitem(sys.modules, "cumesh", mesh_library)
    monkeypatch.setattr(torch.Tensor, "cuda", lambda tensor: tensor)
    monkeypatch.setattr(export, "_sample_volume", lambda _, __, points: torch.ones(len(points), 5))


@pytest.mark.parametrize("reproject", [False, True])
def test_the_projection_paints_the_colours_before_the_model_is_turned(monkeypatch, reproject):
    vertices = torch.tensor([[0.0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])
    faces = torch.tensor([[0, 1, 2], [0, 2, 3]], dtype=torch.int32)
    fake_mesh_library(monkeypatch, vertices)
    order, painted = [], []

    def project(points, triangles, uvs, texture, positions, normals, colours, picture, **_):
        order.append("reproject")
        assert torch.equal(points, vertices)  # TRELLIS.2's axes, not yet turned
        assert picture == "cut-out"
        assert texture.shape == (4, 4, 3) and len(positions) == len(normals) == len(colours) == 16
        green = torch.tensor([0.0, 1.0, 0.0]).expand(len(colours), 3)
        return green, {"accepted": True, "iou": 0.9}

    def straighten(points, normals, triangles):
        order.append("straighten")
        return points, normals, 0.0

    def board(points, normals, uvs, triangles, texture):
        painted.append(texture)
        return b"preview"

    monkeypatch.setattr(export.reproject, "reproject", project)
    monkeypatch.setattr(export, "straighten_mesh", straighten)
    monkeypatch.setattr(export.views, "board", board)
    small_pictures(monkeypatch)
    mesh = SimpleNamespace(
        vertices=vertices,
        faces=faces,
        layout={"base_color": slice(3), "metallic": slice(3, 4), "roughness": slice(4, 5)},
    )
    settings = export.Preset(faces=100_000, texture_size=4, normal_map=False, reproject=reproject)
    result = export.export_glb(mesh, 512, settings, lambda *_: None, cut_out="cut-out")
    if reproject:
        assert order == ["reproject", "straighten"]
        assert result.facts["reprojection"] == {"accepted": True, "iou": 0.9}
        assert painted[0].reshape(-1, 3).tolist() == [[0.0, 1.0, 0.0]] * 16
    else:
        assert order == ["straighten"]
        assert result.facts["reprojection"] == {"accepted": False, "skipped": "turned_off"}
        assert painted[0].reshape(-1, 3).tolist() == [[1.0, 1.0, 1.0]] * 16


def test_a_projection_that_fails_keeps_the_baked_colours_of_the_export(monkeypatch):
    vertices = torch.tensor([[0.0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])
    faces = torch.tensor([[0, 1, 2], [0, 2, 3]], dtype=torch.int32)
    fake_mesh_library(monkeypatch, vertices)
    painted = []

    def broken(*_, **__):
        raise RuntimeError("out of memory")

    def straighten(points, normals, triangles):
        return points, normals, 0.0

    def board(points, normals, uvs, triangles, texture):
        painted.append(texture)
        return b"preview"

    monkeypatch.setattr(export.reproject, "_reproject", broken)
    monkeypatch.setattr(export, "straighten_mesh", straighten)
    monkeypatch.setattr(export.views, "board", board)
    small_pictures(monkeypatch)
    mesh = SimpleNamespace(
        vertices=vertices,
        faces=faces,
        layout={"base_color": slice(3), "metallic": slice(3, 4), "roughness": slice(4, 5)},
    )
    settings = export.Preset(faces=100_000, texture_size=4, normal_map=False, reproject=True)
    # The model is the result here, and the projection a finish: the export is not lost with it.
    result = export.export_glb(mesh, 512, settings, lambda *_: None, cut_out="cut-out")
    assert result.facts["reprojection"] == {"accepted": False, "skipped": "error"}
    assert painted[0].reshape(-1, 3).tolist() == [[1.0, 1.0, 1.0]] * 16


def test_an_export_runs_the_ordered_kernels_and_puts_the_setting_back(monkeypatch):
    # The straightening runs here. It draws 30,000 points on the triangles: on a square of two
    # triangles, two points about 15,000 times each, and its symmetry search took 10 s over them.
    vertices, faces = grid(8)
    faces = faces.int()
    fake_mesh_library(monkeypatch, vertices)
    during = []

    def board(*_):
        during.append(torch.are_deterministic_algorithms_enabled())
        return b"preview"

    monkeypatch.setattr(export.views, "board", board)
    small_pictures(monkeypatch)
    mesh = SimpleNamespace(
        vertices=vertices,
        faces=faces,
        layout={"base_color": slice(3), "metallic": slice(3, 4), "roughness": slice(4, 5)},
    )
    settings = export.Preset(faces=100_000, texture_size=4, normal_map=False)
    assert not torch.are_deterministic_algorithms_enabled()
    first = export.export_glb(mesh, 512, settings, lambda *_: None)
    second = export.export_glb(mesh, 512, settings, lambda *_: None)
    assert during == [True, True]
    assert not torch.are_deterministic_algorithms_enabled()
    assert first.glb == second.glb and first.facts == second.facts
    # Two exports that lost the same triangles would be equal too.
    assert first.facts["face_count"] == len(faces)


def test_the_ordered_kernels_are_put_back_as_they_were_even_after_a_failure():
    torch.use_deterministic_algorithms(True)
    try:
        with pytest.raises(RuntimeError), export.same_result_every_run():
            assert torch.is_deterministic_algorithms_warn_only_enabled()
            raise RuntimeError("stopped")
        assert torch.are_deterministic_algorithms_enabled()
        assert not torch.is_deterministic_algorithms_warn_only_enabled()
    finally:
        torch.use_deterministic_algorithms(False)
    with pytest.raises(RuntimeError), export.same_result_every_run():
        raise RuntimeError("stopped")
    assert not torch.are_deterministic_algorithms_enabled()


def test_smoothing_twice_gives_the_same_vertices_to_the_last_bit():
    vertices, faces = sphere(noise=0.2)
    with export.same_result_every_run():
        first = smooth(vertices, faces, 5)
        second = smooth(vertices, faces, 5)
    assert torch.equal(first, second)


def test_sharpening_leaves_a_flat_texture_alone_and_widens_an_edge():
    flat = torch.full((32, 32, 3), 0.4)
    assert torch.allclose(sharpen(flat, 1.0), flat, atol=1e-6)
    step = torch.full((32, 32, 3), 0.3)
    step[:, 16:] = 0.6
    sharp = sharpen(step, 0.8)
    assert sharp.shape == step.shape
    # Darker just before the edge, lighter just after it, unchanged far from it.
    assert sharp[16, 15, 0] < 0.3 and sharp[16, 16, 0] > 0.6
    assert torch.allclose(sharp[:, 2], step[:, 2], atol=1e-3)
    assert float(sharp.min()) >= 0.0 and float(sharp.max()) <= 1.0


def test_an_undecided_metal_map_is_pushed_to_one_side():
    metallic = torch.tensor([0.0, 0.5, 0.65, 0.775, 0.9, 1.0])
    decided = decide_metal(metallic)
    assert decided.tolist() == pytest.approx([0.0, 0.0, 0.0, 0.5, 1.0, 1.0])


def test_the_presets_leave_the_fine_settings_neutral():
    for preset in PRESETS.values():
        assert (preset.smoothing, preset.sharpness, preset.crisp_metal) == (0, 0.0, False)
