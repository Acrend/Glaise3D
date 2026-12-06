"""The board of views, drawn on the CPU from a cube whose six faces have six colours."""

from __future__ import annotations

import io

import pytest
import torch
from PIL import Image

from glaise_shape import views
from glaise_shape.views import TILE, VIEWS, View, board, render, rotation

# One colour per face, each in its own cell of a 4 x 2 texture.
COLOURS = {
    "+z": (1.0, 0.0, 0.0),
    "-z": (0.0, 1.0, 0.0),
    "+x": (0.0, 0.0, 1.0),
    "-x": (1.0, 1.0, 0.0),
    "+y": (1.0, 0.0, 1.0),
    "-y": (0.0, 1.0, 1.0),
}
# The four corners of each face, anticlockwise seen from outside.
FACES = {
    "+z": [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)],
    "-z": [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)],
    "+x": [(1, -1, 1), (1, -1, -1), (1, 1, -1), (1, 1, 1)],
    "-x": [(-1, -1, -1), (-1, -1, 1), (-1, 1, 1), (-1, 1, -1)],
    "+y": [(-1, 1, 1), (1, 1, 1), (1, 1, -1), (-1, 1, -1)],
    "-y": [(-1, -1, -1), (1, -1, -1), (1, -1, 1), (-1, -1, 1)],
}
NORMALS = {
    "+z": (0, 0, 1),
    "-z": (0, 0, -1),
    "+x": (1, 0, 0),
    "-x": (-1, 0, 0),
    "+y": (0, 1, 0),
    "-y": (0, -1, 0),
}


def cube():
    """`(positions, normals, uvs, faces, texture)` of a cube of side 2 around the origin."""
    positions, normals, uvs, faces = [], [], [], []
    texture = torch.zeros(2, 4, 3)
    for index, (name, corners) in enumerate(FACES.items()):
        row, column = divmod(index, 4)
        texture[row, column] = torch.tensor(COLOURS[name])
        first = len(positions)
        positions += corners
        normals += [NORMALS[name]] * 4
        # Every corner reads the centre of the face's own cell: one flat colour per face.
        uvs += [((column + 0.5) / 4, (row + 0.5) / 2)] * 4
        faces += [(first, first + 1, first + 2), (first, first + 2, first + 3)]
    return (
        torch.tensor(positions, dtype=torch.float32),
        torch.tensor(normals, dtype=torch.float32),
        torch.tensor(uvs, dtype=torch.float32),
        torch.tensor(faces),
        texture,
    )


def hue(pixel) -> tuple[int, int, int]:
    """Which of the three channels of a pixel are lit: the colour, whatever the shading."""
    return tuple(int(value > 0.3) for value in pixel.tolist())


@pytest.mark.parametrize(
    ("view", "face"),
    [(VIEWS[0], "+z"), (VIEWS[1], "+x"), (VIEWS[2], "-z"), (VIEWS[3], "-x")],
    ids=lambda value: getattr(value, "label", value),
)
def test_each_side_view_shows_the_face_that_looks_at_its_camera(view, face):
    coloured, clay = render(*cube(), view, 64)
    assert hue(coloured[32, 32]) == tuple(int(c) for c in COLOURS[face])
    # The corner of the picture is outside the model: the background, in both pictures.
    assert coloured[0, 0].tolist() == pytest.approx([views.BACKGROUND] * 3)
    assert clay[0, 0].tolist() == pytest.approx([views.BACKGROUND] * 3)
    # Clay has no colour.
    assert clay[32, 32, 0] == clay[32, 32, 1] == clay[32, 32, 2]


def test_a_raised_view_shows_the_top_above_the_sides():
    coloured, _ = render(*cube(), View("above", 35, 25), 128)
    column = [hue(coloured[row, 64]) for row in range(128)]
    seen = [colour for colour in dict.fromkeys(column) if colour != (1, 1, 1)]
    # From top to bottom along the middle: the top face, then the edge between front and side.
    assert seen[0] == (1, 0, 1)
    assert set(seen[1:]) <= {(1, 0, 0), (0, 0, 1)} and seen[1:]


def test_the_model_keeps_one_scale_and_fits_in_every_view():
    for view in VIEWS:
        coloured, _ = render(*cube(), view, 64)
        drawn = (coloured != views.BACKGROUND).any(dim=-1)
        rows, columns = torch.nonzero(drawn, as_tuple=True)
        assert int(rows.min()) > 0 and int(rows.max()) < 63
        assert int(columns.min()) > 0 and int(columns.max()) < 63


def test_the_camera_turns_without_deforming():
    for view in VIEWS:
        matrix = rotation(view)
        assert torch.allclose(matrix @ matrix.T, torch.eye(3), atol=1e-6)
        assert float(torch.det(matrix)) == pytest.approx(1.0)


def test_the_board_holds_the_coloured_views_then_the_clay_ones():
    image = Image.open(io.BytesIO(board(*cube())))
    assert image.format == "PNG" and image.mode == "RGB"
    assert image.size == (3 * TILE, 4 * TILE)
    centre = TILE // 2
    # First tile: the front, red. The tile two rows below is the same view in clay: grey.
    red, green, blue = image.getpixel((centre, centre))
    assert red > 100 and green < 30 and blue < 30
    grey = image.getpixel((centre, 2 * TILE + centre))
    assert grey[0] == grey[1] == grey[2] and 40 < grey[0] < 230


def test_a_large_texture_is_reduced_before_it_is_read(monkeypatch):
    monkeypatch.setattr(views, "TEXTURE_LIMIT", 2)
    positions, normals, uvs, faces, _ = cube()
    # One flat colour, on more texels than the limit: the board comes out in that colour.
    image = Image.open(
        io.BytesIO(board(positions, normals, uvs, faces, torch.full((8, 8, 3), 0.5)))
    )
    red, green, blue = image.getpixel((TILE // 2, TILE // 2))
    assert red == green == blue and 60 < red < 128
