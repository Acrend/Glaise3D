"""The board of views: its layout, its orientation, and that the merge writes it."""

from __future__ import annotations

import io
import time

import numpy as np
import pytest
import trimesh
from conftest import make_job, relative
from PIL import Image

from glaise_assembly import views
from glaise_assembly.rasterise import rasterise_view
from glaise_assembly.views import COLUMNS, TILE, VIEWS, View, board, render
from glaise_assembly.worker import AssemblyWorker, MergeParams
from glaise_worker.params import parse

RED, GREEN, BLUE, YELLOW, WHITE = (
    (1.0, 0.0, 0.0),
    (0.0, 1.0, 0.0),
    (0.0, 0.0, 1.0),
    (1.0, 1.0, 0.0),
    (1.0, 1.0, 1.0),
)


def box(low, high, colour_index):
    """Positions, normals, UVs and faces of a box whose every corner reads one texel."""
    x, y, z = zip(low, high, strict=True)
    corners = np.array([(a, b, c) for a in x for b in y for c in z], dtype=float)
    # Flat shading would need split vertices; averaged normals are enough for these tests.
    normals = corners - corners.mean(axis=0)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    uvs = np.full((8, 2), ((colour_index + 0.5) / 5, 0.5))
    faces = []
    for a, b, c, d in [
        (0, 1, 3, 2),  # -x
        (4, 6, 7, 5),  # +x
        (0, 4, 5, 1),  # -y
        (2, 3, 7, 6),  # +y
        (0, 2, 6, 4),  # -z
        (1, 5, 7, 3),  # +z
    ]:
        faces += [(a, b, c), (a, c, d)]
    return corners, normals, uvs, np.array(faces)


def join(*boxes):
    offsets = np.cumsum([0] + [len(b[0]) for b in boxes[:-1]])
    return (
        np.concatenate([b[0] for b in boxes]),
        np.concatenate([b[1] for b in boxes]),
        np.concatenate([b[2] for b in boxes]),
        np.concatenate([b[3] + o for b, o in zip(boxes, offsets, strict=True)]),
    )


# One texel per colour, in a row of five.
TEXTURE = np.array([[RED, GREEN, BLUE, YELLOW, WHITE]], dtype=np.float32)


def asymmetric_model():
    """A white block, a red nose out of its front (+Z) in its upper half, and a blue arm out of
    its +X side in its lower half. Nothing is symmetric, so a mirrored or upside-down view
    shows the red and the blue on the wrong side."""
    return join(
        box((-1, -1, -1), (1, 1, 1), 4),
        box((-0.2, 0.3, 1), (0.2, 0.7, 1.6), 0),
        box((1, -0.8, -0.2), (1.6, -0.4, 0.2), 2),
    )


def where(picture, colour):
    """The centre (column, row) of the pixels that are mostly `colour`, in fractions of the cell."""
    want = np.array(colour) > 0.5
    mask = picture[..., want].min(axis=-1) > 0.3
    if not want.all():
        mask &= picture[..., ~want].max(axis=-1) < 0.15
    assert mask.sum() > 20, f"{colour} is not visible"
    rows, columns = np.nonzero(mask)
    side = picture.shape[0]
    return columns.mean() / side, rows.mean() / side


def seen_from(view):
    coloured, _ = render(*asymmetric_model(), TEXTURE, view, 256)
    return coloured


def test_front_view_has_the_nose_above_and_the_arm_to_the_right_and_below():
    picture = seen_from(View("front", 0, 0))
    red_x, red_y = where(picture, RED)
    blue_x, blue_y = where(picture, BLUE)
    assert blue_x > red_x + 0.15  # the arm is on the model's +X side: right in the front view
    assert blue_y > red_y + 0.15  # Y is up: the nose is above the arm


def test_side_view_stands_on_the_plus_x_side_with_the_front_on_the_left():
    # The arm points at the camera and the model's front (+Z) is on the left of the picture.
    picture = seen_from(View("side", 90, 0))
    red_x, red_y = where(picture, RED)
    blue_x, blue_y = where(picture, BLUE)
    assert red_x < blue_x - 0.15
    assert red_y < blue_y - 0.15


def test_top_view_has_the_front_at_the_bottom_and_plus_x_on_the_right():
    picture = seen_from(View("above", 0, 90))
    red_x, red_y = where(picture, RED)
    blue_x, blue_y = where(picture, BLUE)
    assert red_y > blue_y + 0.15  # the nose (+Z) is towards the bottom of the picture
    assert blue_x > red_x + 0.15  # the arm (+X) is on the right


def test_back_view_mirrors_the_front():
    picture = seen_from(View("back", 180, 0))
    assert where(picture, BLUE)[0] < 0.5  # the arm (+X) is on the left, seen from behind
    with pytest.raises(AssertionError, match="not visible"):
        where(picture, RED)  # the nose points away from the camera, behind the block


def test_the_texture_is_read_upright_and_not_mirrored():
    # A quad facing +Z. In the texture (row 0 at the top, as in glTF) the top left is red, the
    # top right blue, the bottom left yellow, the bottom right green.
    corners = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], dtype=float)
    uvs = np.array([(0, 1), (1, 1), (1, 0), (0, 0)], dtype=float)  # v grows downwards
    normals = np.tile((0.0, 0.0, 1.0), (4, 1))
    faces = np.array([(0, 1, 2), (0, 2, 3)])
    texture = np.zeros((2, 2, 3), np.float32)
    texture[0, 0], texture[0, 1], texture[1, 0], texture[1, 1] = RED, BLUE, YELLOW, GREEN
    picture, _ = render(corners, normals, uvs, faces, texture, View("front", 0, 0), 128)
    assert where(picture, RED)[0] < 0.5 and where(picture, RED)[1] < 0.5
    assert where(picture, BLUE)[0] > 0.5 and where(picture, BLUE)[1] < 0.5
    assert where(picture, YELLOW)[0] < 0.5 and where(picture, YELLOW)[1] > 0.5
    assert where(picture, GREEN)[0] > 0.5 and where(picture, GREEN)[1] > 0.5


def test_the_board_has_the_layout_of_the_shape_workers_board():
    image = Image.open(io.BytesIO(board(*asymmetric_model(), TEXTURE)))
    assert image.format == "PNG" and image.mode == "RGB"
    assert (COLUMNS, TILE, views.OVERSAMPLING) == (3, 512, 2)
    assert image.size == (3 * 512, 4 * 512)
    assert [view.label for view in VIEWS] == [
        "front",
        "side",
        "back",
        "other side",
        "front, from above",
        "back, from above",
    ]
    assert [(view.azimuth, view.elevation) for view in VIEWS] == [
        (0, 0),
        (90, 0),
        (180, 0),
        (270, 0),
        (35, 25),
        (215, 25),
    ]
    background = round(views.BACKGROUND * 255)
    pixels = np.asarray(image)
    for row in range(4):
        for column in range(3):
            cell = pixels[row * 512 : (row + 1) * 512, column * 512 : (column + 1) * 512]
            drawn = (cell != background).any(axis=-1)
            # The model is visible in every cell, and does not touch the edge.
            assert drawn[20:, :].sum() > 5000, (row, column)
            assert not drawn[-1].any() and not drawn[:, -1].any() and not drawn[:, 0].any()
    # The second half of the board is clay: no colour.
    clay = pixels[2 * 512 :, :]
    assert (clay[..., 0] == clay[..., 1]).all() and (clay[..., 1] == clay[..., 2]).all()


def test_front_and_back_differ_for_an_asymmetric_texture():
    image = np.asarray(Image.open(io.BytesIO(board(*asymmetric_model(), TEXTURE))))

    def reddish(cell):
        red, other = cell[..., 0].astype(int), cell[..., 1:].astype(int).max(axis=-1)
        return int((red > other + 80).sum())

    front, back = image[:512, :512], image[:512, 2 * 512 : 3 * 512]
    assert reddish(front) > 1000  # the red nose is on the front
    assert reddish(back) == 0  # and it is not on the back


def test_the_rasteriser_keeps_the_nearest_triangle_whatever_the_order():
    xy = np.array([(0.1, 0.1), (0.9, 0.1), (0.5, 0.9)] * 2)
    depth = np.array([0.8, 0.8, 0.8, 0.2, 0.2, 0.2])
    for faces in ([(0, 1, 2), (3, 4, 5)], [(3, 4, 5), (0, 1, 2)]):
        face_map, weights = rasterise_view(xy, depth, np.array(faces), 32)
        nearest = faces.index((3, 4, 5))
        assert (face_map[face_map >= 0] == nearest).all()
        assert np.allclose(weights[face_map >= 0].sum(axis=-1), 1.0)


def test_a_dense_model_is_drawn_in_a_few_seconds():
    # About 20,000 faces from a sphere: not a benchmark, a guard against a per-triangle loop.
    sphere = trimesh.creation.icosphere(subdivisions=5)
    started = time.monotonic()
    rasterise_view(
        np.asarray(sphere.vertices)[:, :2] * 0.45 + 0.5,
        -np.asarray(sphere.vertices)[:, 2],
        np.asarray(sphere.faces),
        1024,
    )
    assert time.monotonic() - started < 5


def _quadrants(path):
    """A GLB of a quad facing +Z with four coloured quadrants, red top left, blue top right,
    yellow bottom left, green bottom right, as a viewer shows it."""
    texture = np.zeros((64, 64, 3), np.uint8)
    for rows, columns, colour in [
        (slice(0, 32), slice(0, 32), RED),
        (slice(0, 32), slice(32, 64), BLUE),
        (slice(32, 64), slice(0, 32), YELLOW),
        (slice(32, 64), slice(32, 64), GREEN),
    ]:
        texture[rows, columns] = np.array(colour) * 255
    # trimesh holds v upwards (the bottom of the picture is v = 0) and writes the file for glTF.
    uv = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], dtype=float)
    mesh = trimesh.Trimesh(
        [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)],
        [(0, 1, 2), (0, 2, 3)],
        vertex_normals=np.tile((0.0, 0.0, 1.0), (4, 1)),
        process=False,
        visual=trimesh.visual.TextureVisuals(
            uv=uv,
            material=trimesh.visual.material.PBRMaterial(
                baseColorTexture=Image.fromarray(texture, "RGB")
            ),
        ),
    )
    mesh.export(path)
    return path


def test_merge_writes_a_board_that_reads_the_atlas_the_way_a_viewer_does(data_dir):
    folder = data_dir / "quadrants"
    folder.mkdir(exist_ok=True)
    first, second = _quadrants(folder / "a.glb"), _quadrants(folder / "b.glb")
    move = np.eye(4)
    move[0, 3] = 2.5
    params = parse(
        MergeParams,
        {
            "master": "quadrants/a.glb",
            "atlas": 1024,
            "pieces": [
                {"model": first.relative_to(data_dir).as_posix()},
                {"model": second.relative_to(data_dir).as_posix(), "matrix": move.ravel().tolist()},
            ],
        },
    )
    job, _ = make_job(data_dir, "quadrants")
    result = AssemblyWorker().merge(params, job)
    assert [(a.role, a.media_type, a.path) for a in result.artefacts] == [
        ("model", "model/gltf-binary", "jobs/quadrants/model.glb"),
        ("views", "image/png", "jobs/quadrants/views.png"),
    ]
    front = np.asarray(Image.open(data_dir / result.artefacts[1].path).convert("RGB"))[:512, :512]
    picture = front.astype(np.float32) / 255
    red, blue = where(picture, RED), where(picture, BLUE)
    yellow, green = where(picture, YELLOW), where(picture, GREEN)
    assert red[1] < yellow[1] and blue[1] < green[1]  # red and blue are above
    assert red[0] < blue[0] and yellow[0] < green[0]  # red and yellow are on the left


def test_the_merge_task_lists_the_views_artefact(files, data_dir):
    params = parse(
        MergeParams,
        {
            "master": relative(files, "master", data_dir),
            "atlas": 1024,
            "pieces": [
                {"model": relative(files, "body", data_dir)},
                {"model": relative(files, "arm", data_dir)},
            ],
        },
    )
    job, _ = make_job(data_dir, "merge-views")
    result = AssemblyWorker().merge(params, job)
    roles = [artefact.role for artefact in result.artefacts]
    assert roles == ["model", "views"]
    image = Image.open(data_dir / result.artefacts[1].path)
    assert image.size == (3 * TILE, 4 * TILE)
