"""Repaint a textured GLB on the CPU with six flat painted views per pass."""

from __future__ import annotations

import io
import itertools
from functools import partial

import numpy as np
import pytest
import torch
from PIL import Image
from test_glb import image_bytes, pack, parse
from test_repaint import cube

from glaise_shape import camera, glb, mvadapter, repaint, repaint_job, reproject, ultratex
from glaise_worker import ModelMissing

SIDE = 64
ALBEDO = np.array(
    [[231, 40, 30], [20, 198, 70], [60, 75, 235], [220, 207, 42], [201, 60, 203], [33, 207, 222]],
    dtype=np.uint8,
)
MATERIAL = np.array([[255, 65 + 20 * view, 175 - 20 * view] for view in range(6)], np.uint8)


class FlatPainter:
    device = "cpu"
    rig = repaint.ULTRATEX_RIG
    sides = (SIDE, 2 * SIDE)
    passes = ultratex.Painter.passes
    canvas = ultratex.Painter.canvas

    def __init__(self):
        self.calls = []

    def prepare(self, positions, normals, faces, frame, cut_out, side):
        self.side = side
        return ultratex.Views(
            repaint.render_normals(positions, normals, faces, frame, size=SIDE),
            repaint.reference(cut_out),
            side,
        )

    def paint(self, views, which, seed, on_step):
        assert views.normals.shape == (6, SIDE, SIDE, 4)
        assert (views.normals[:, SIDE // 2, SIDE // 2, 3] == 255).all()
        assert views.picture.mode == "RGBA" and views.picture.width == views.picture.height

        return self.paint_flat(which, seed, on_step)

    def paint_flat(self, which, seed, on_step):
        self.calls.append((which, seed))
        for step in range(1, which.steps + 1):
            on_step(step, which.steps)
        colours = MATERIAL if which is ultratex.MATERIAL else ALBEDO
        return np.broadcast_to(colours[:, None, None, :], (6, SIDE, SIDE, 3)).copy()


class FlatMVAdapter(FlatPainter):
    rig = repaint.MV_ADAPTER_RIG
    passes = mvadapter.Painter.passes
    canvas = mvadapter.Painter.canvas

    def prepare(self, positions, normals, faces, frame, cut_out, side):
        self.side = side
        return mvadapter.Painter.prepare(self, positions, normals, faces, frame, cut_out, side)

    def paint(self, views, which, seed, on_step):
        assert views.control.shape == (6, 6, SIDE, SIDE)
        assert views.picture.mode == "RGB"
        return self.paint_flat(which, seed, on_step)


@pytest.fixture(scope="module", autouse=True)
def limit_threads():
    before = torch.get_num_threads()
    torch.set_num_threads(2)
    yield
    torch.set_num_threads(before)


@pytest.fixture
def small_drawings(monkeypatch):
    monkeypatch.setattr(repaint_job, "bake", partial(repaint_job.bake, depth_size=SIDE))
    monkeypatch.setattr(
        camera, "fit_camera", partial(camera.fit_camera, starts=((0.0, 0.0),), size=SIDE)
    )
    monkeypatch.setattr(
        reproject, "reproject", partial(reproject.reproject, size=SIDE, fit_size=SIDE)
    )
    monkeypatch.setattr(repaint_job.views, "TILE", 32)


def subdivide(charts, steps):
    axis = torch.linspace(0, 1, steps + 1)
    y, x = torch.meshgrid(axis, axis, indexing="ij")
    return torch.cat(
        [
            a + x.reshape(-1, 1) * (b - a) + y.reshape(-1, 1) * (d - a)
            for a, b, _, d in charts.reshape(6, 4, -1)
        ]
    )


@pytest.fixture
def boxed_model():
    corners, normals, _, chart_corners = cube()
    steps = 4
    side = steps + 1
    start = torch.arange(side**2).reshape(side, side)[:-1, :-1].flatten()
    low = start + side
    triangles = torch.stack((start, start + 1, low + 1, start, low + 1, low), dim=1).reshape(-1, 3)
    faces = torch.cat([triangles + side**2 * face for face in range(6)])
    positions = subdivide(corners, steps)
    uvs = subdivide(chart_corners, steps)
    base = np.full((SIDE, SIDE, 3), (75, 100, 125), dtype=np.uint8)
    material = np.full_like(base, (255, 145, 30))
    material[:, :, 1] = np.arange(SIDE) + 145
    model = glb.Model(
        positions.numpy(),
        normals[::4].repeat_interleave(side**2, dim=0).numpy(),
        uvs.numpy(),
        faces.numpy(),
        image_bytes(base),
        image_bytes(material),
        normal_png=image_bytes(np.full_like(base, (128, 128, 255))),
    )
    surface = camera.Surface(
        vertices=positions / 2,
        faces=faces,
        uvs=uvs,
        texture=torch.from_numpy(base).float() / 255,
    )
    drawing = surface.draw(camera.start(0, 0), SIDE)
    colour = (surface.colour(drawing) * 255).round().byte()
    alpha = drawing.covered.byte()[:, :, None] * 255
    picture = Image.fromarray(torch.cat((colour, alpha), dim=2).numpy())
    centres = (chart_corners.reshape(6, 4, 2).mean(dim=1) * SIDE).long().numpy()
    return glb.encode(model), picture, centres


@pytest.mark.parametrize(
    ("painter_type", "materials", "reprojection"),
    [(FlatPainter, False, False), (FlatPainter, True, True), (FlatMVAdapter, True, False)],
)
def test_repaint_glb_keeps_the_mesh_and_bakes_the_painted_views(
    boxed_model, small_drawings, painter_type, materials, reprojection, monkeypatch
):
    source, picture, centres = boxed_model
    painter = painter_type()
    is_mv = painter_type is FlatMVAdapter
    materials_painted = materials and not is_mv
    progress, steps = [], []

    def unexpected_fit(*args, **kwargs):
        pytest.fail("the projection must reuse the camera found for the repaint")

    monkeypatch.setattr(reproject, "fit_camera", unexpected_fit)
    result = repaint_job.repaint_glb(
        source,
        picture,
        painter,
        repaint_job.Options(7, materials, reprojection, SIDE),
        lambda *args: progress.append(args),
        lambda *args: steps.append(args),
    )
    before, after = glb.decode(source), glb.decode(result.glb)
    for attribute in ("positions", "normals", "uvs", "triangles"):
        np.testing.assert_array_equal(getattr(after, attribute), getattr(before, attribute))
    assert after.normal_png == before.normal_png and after.double_sided == before.double_sided
    assert not np.array_equal(after.base_colour, before.base_colour)
    # The charts belong to glTF +X, -X, +Y, -Y, +Z, -Z, in that order.
    by_view = [1, 3, 4, 5, 0, 2] if is_mv else [3, 1, 4, 5, 0, 2]
    x, y = centres.T
    if not materials_painted:
        np.testing.assert_allclose(after.base_colour[y, x], ALBEDO[by_view], atol=1)
        np.testing.assert_array_equal(after.metallic_roughness, before.metallic_roughness)
    else:
        np.testing.assert_allclose(after.metallic_roughness[y, x], MATERIAL[by_view], atol=1)

    assert result.facts["materials"] is materials_painted
    assert type(result.facts["texture_size"]) is int and result.facts["texture_size"] == SIDE
    assert painter.side == SIDE and result.facts["view_size"] == SIDE
    assert type(result.facts["face_count"]) is int and result.facts["face_count"] == 192
    for key in ("azimuth_degrees", "picture_iou", "coverage"):
        assert type(result.facts[key]) is float
    assert abs(result.facts["azimuth_degrees"]) < 2
    assert result.facts["picture_iou"] > 0.95 and result.facts["coverage"] > 0.95
    assert isinstance(result.facts["reprojection"], dict)
    if reprojection:
        assert result.facts["reprojection"]["accepted"] is True
        assert result.facts["reprojection"]["azimuth_degrees"] == result.facts["azimuth_degrees"]
    else:
        assert result.facts["reprojection"] == {"accepted": False, "skipped": "turned_off"}

    passes = (mvadapter.PAINT,) if is_mv else (ultratex.ALBEDO,)
    if materials_painted:
        passes += (ultratex.MATERIAL,)
    assert painter.calls == [(which, 7) for which in passes]
    assert steps == [
        (which.name, step, which.steps) for which in passes for step in range(1, which.steps + 1)
    ]
    assert progress[0][0] == "preparing" and progress[-1][0] == "writing"
    with Image.open(io.BytesIO(result.views)) as board:
        assert board.format == "PNG" and board.size == (96, 128)
    with Image.open(io.BytesIO(result.painted)) as painted:
        assert painted.format == "PNG" and painted.size == (3 * SIDE, 2 * SIDE)
        pixels = np.asarray(painted)[SIDE // 2 :: SIDE, SIDE // 2 :: SIDE]
        order = [0, 1, 2, 3, 4, 5] if is_mv else [0, 1, 3, 2, 4, 5]
        np.testing.assert_array_equal(pixels.reshape(6, 3), ALBEDO[order])


def test_project_glb_keeps_the_mesh_and_lays_the_picture_where_it_faces_the_surface(
    boxed_model, small_drawings
):
    source, picture, centres = boxed_model
    # The picture of the model, brighter: what the projection brings can be told from what the
    # model held. The hue is the model's, because the projection leaves out a picture whose hue
    # is not that of the surface under it (`reproject.AGREE_CUT`).
    brighter = (105, 140, 175)
    pixels = np.asarray(picture).copy()
    pixels[..., :3] = np.where(pixels[..., 3:] > 0, brighter, 0)
    progress = []
    result = repaint_job.project_glb(
        source, Image.fromarray(pixels), "cpu", lambda *args: progress.append(args)
    )
    before, after = glb.decode(source), glb.decode(result.glb)
    for attribute in ("positions", "normals", "uvs", "triangles"):
        np.testing.assert_array_equal(getattr(after, attribute), getattr(before, attribute))
    assert after.normal_png == before.normal_png and after.double_sided == before.double_sided
    np.testing.assert_array_equal(after.metallic_roughness, before.metallic_roughness)

    # The charts belong to glTF +X, -X, +Y, -Y, +Z, -Z: the picture looks at +Z and sees no other.
    # A texture this small has too few texels for the palette of the rest to be matched
    # (`reproject.PALETTE_MIN_TEXELS`), so the other charts stay exactly as they were.
    x, y = centres.T
    np.testing.assert_allclose(after.base_colour[y[4], x[4]], brighter, atol=3)
    unseen = [0, 1, 2, 3, 5]
    np.testing.assert_array_equal(
        after.base_colour[y[unseen], x[unseen]], before.base_colour[y[unseen], x[unseen]]
    )

    assert result.facts["reprojection"]["accepted"] is True
    assert abs(result.facts["azimuth_degrees"]) < 2 and result.facts["picture_iou"] > 0.95
    assert (result.facts["texture_size"], result.facts["face_count"]) == (SIDE, 192)
    assert [stage for stage, _, _ in progress] == ["preparing", "texturing", "writing"]
    with Image.open(io.BytesIO(result.views)) as board:
        assert board.format == "PNG"


def test_a_picture_that_does_not_fit_leaves_the_texture_as_it_is(boxed_model, small_drawings):
    source, picture, _ = boxed_model
    # A thin bar: no camera makes the cube look like it.
    pixels = np.zeros_like(np.asarray(picture))
    middle = pixels.shape[1] // 2
    pixels[:, middle - 2 : middle + 2] = (105, 140, 175, 255)
    result = repaint_job.project_glb(source, Image.fromarray(pixels), "cpu", lambda *args: None)

    before, after = glb.decode(source), glb.decode(result.glb)
    np.testing.assert_array_equal(after.positions, before.positions)
    np.testing.assert_array_equal(after.base_colour, before.base_colour)
    projection = result.facts["reprojection"]
    assert projection["accepted"] is False and projection["skipped"] == "low_overlap"
    assert result.facts["picture_iou"] < reproject.MIN_IOU


def test_a_projection_refuses_a_mesh_without_uvs(boxed_model):
    source, picture, _ = boxed_model
    document, binary = parse(source)
    del document["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]
    with pytest.raises(ValueError, match="TEXCOORD_0"):
        repaint_job.project_glb(pack(document, binary), picture, "cpu", lambda *args: None)


def test_repaint_refuses_a_mesh_without_uvs(boxed_model):
    source, picture, _ = boxed_model
    document, binary = parse(source)
    del document["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]
    painter = FlatPainter()
    with pytest.raises(ValueError, match="TEXCOORD_0"):
        repaint_job.repaint_glb(
            pack(document, binary),
            picture,
            painter,
            repaint_job.Options(7, True, True, SIDE),
            lambda *args: None,
            lambda *args: None,
        )
    assert not painter.calls


def test_a_painter_paints_at_its_usual_side_unless_one_it_offers_is_asked_for():
    painter = FlatPainter()
    assert repaint_job.view_side(painter, None) == SIDE
    assert repaint_job.view_side(painter, 2 * SIDE) == 2 * SIDE
    with pytest.raises(ValueError, match=f"views of {SIDE}, {2 * SIDE} pixels, not 1536"):
        repaint_job.view_side(painter, 1536)


def test_the_painters_offer_larger_views_and_plan_the_memory_they_take():
    assert ultratex.Painter.sides == (1024, 1536, 2048)
    assert mvadapter.Painter.sides == (768, 1024)
    for model, painter in (
        (repaint_job.ULTRATEX, ultratex.Painter),
        (repaint_job.MV_ADAPTER, mvadapter.Painter),
    ):
        # Every side above the usual one is planned with figures of its own, larger each time.
        assert [need.param for need in model.needs] == ["view_size"] * (len(painter.sides) - 1)
        assert tuple(need.at_least for need in model.needs) == painter.sides[1:]
        figures = [(model.vram_mb, model.ram_mb)]
        figures += [(need.vram_mb, need.ram_mb) for need in model.needs]
        assert all(
            larger[0] > smaller[0] and larger[1] >= smaller[1]
            for smaller, larger in itertools.pairwise(figures)
        )


def test_ultratex_requires_a_download_from_the_models_window(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    with pytest.raises(ModelMissing) as error:
        repaint_job.ultratex_folder()
    assert str(error.value) == (
        "Download UltraTex in the Models window after accepting its non-commercial licence."
    )
