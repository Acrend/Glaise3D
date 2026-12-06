"""Pictures of an assembled model from several sides, gathered on one board.

The same board as the shape worker draws for the model it makes (`glaise_shape/views.py`, ADR
0020): the model seen from six sides with its colours, then from the same six sides in plain
clay, where only the shape shows. The layout, the order and labels of the views, the cell size,
the background, the light and the clay colour are kept equal to the shape worker's, so that a
person and the judge see boards that look alike. They are repeated here because the two workers
share no code: if you change one, change the other.

It is drawn with NumPy and Pillow alone (this worker has no PyTorch): an orthographic camera, one
light, the base colour only. Conventions: positions are in glTF axes, Y up, the front of the
model towards +Z. A view is named by where the camera stands: `azimuth` turns it around the model
from the front towards the model's +X side, `elevation` raises it.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .rasterise import rasterise_view


@dataclass(frozen=True)
class View:
    label: str
    azimuth: float  # degrees
    elevation: float  # degrees


# Four sides and two raised three-quarter views, which show the top and how the volumes join.
VIEWS = (
    View("front", 0, 0),
    View("side", 90, 0),
    View("back", 180, 0),
    View("other side", 270, 0),
    View("front, from above", 35, 25),
    View("back, from above", 215, 25),
)
COLUMNS = 3
# Side of one view on the board, in pixels. Each is drawn twice as large and reduced, which
# smooths the edges.
TILE = 512
OVERSAMPLING = 2
# The margin left around the model, as a part of the tile.
MARGIN = 0.06
BACKGROUND = 235 / 255  # the light grey the judge puts behind a cut-out picture
CLAY = 0.82
# Where the light of the clay views comes from, in the camera's axes (x right, y up, z towards
# the camera): above and to the left, so that relief casts readable shading.
CLAY_LIGHT = (-0.45, 0.55, 0.7)
# The texture is reduced to this before it is read: a board has far fewer pixels than an atlas
# has texels, and reading a few of them at random would sparkle.
TEXTURE_LIMIT = 1024


def rotation(view: View) -> np.ndarray:
    """The 3 x 3 matrix that takes glTF axes to the camera's (x right, y up, z to the camera)."""
    azimuth, elevation = math.radians(-view.azimuth), math.radians(view.elevation)
    around_y = np.array(
        [
            [math.cos(azimuth), 0.0, math.sin(azimuth)],
            [0.0, 1.0, 0.0],
            [-math.sin(azimuth), 0.0, math.cos(azimuth)],
        ]
    )
    around_x = np.array(
        [
            [1.0, 0.0, 0.0],
            [0.0, math.cos(elevation), -math.sin(elevation)],
            [0.0, math.sin(elevation), math.cos(elevation)],
        ]
    )
    return around_x @ around_y


def render(
    positions: np.ndarray,
    normals: np.ndarray,
    uvs: np.ndarray,
    faces: np.ndarray,
    texture: np.ndarray,
    view: View,
    size: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Return the model seen from `view`, coloured and in clay: two [size, size, 3] pictures.

    `positions` and `normals` are [V, 3] in glTF axes, `uvs` [V, 2], `faces` [F, 3], and
    `texture` is the base colour, [H, W, 3] in 0..1 with row 0 at v = 0 (glTF's convention).
    """
    turn = rotation(view)
    centre = (positions.min(axis=0) + positions.max(axis=0)) / 2
    # The same scale for every view: the sphere around the model fits in the tile.
    radius = max(float(np.linalg.norm(positions - centre, axis=1).max()), 1e-9)
    seen = (positions - centre) @ turn.T / (radius * (1 + MARGIN))  # within -1..1
    xy = np.stack([seen[:, 0], -seen[:, 1]], axis=1) / 2 + 0.5  # y grows downwards in a picture

    face_map, weight_map = rasterise_view(xy, -seen[:, 2], faces, size)
    covered = face_map >= 0
    corners = faces[face_map[covered]]  # [N, 3]
    weights = weight_map[covered][..., None]  # [N, 3, 1]
    normal = _unit((normals[corners] * weights).sum(axis=1) @ turn.T)
    uv = (uvs[corners] * weights).sum(axis=1)
    colour = _sample(texture, uv)

    # Coloured: lit from the camera, softly, so that the colours stay those of the texture.
    facing = np.maximum(normal[:, 2], 0)[:, None]
    coloured = np.full((size, size, 3), BACKGROUND, dtype=np.float32)
    coloured[covered] = colour * (0.62 + 0.38 * facing)
    # Clay: one light from above and the side, so that the relief reads.
    light = _unit(np.array(CLAY_LIGHT, dtype=np.float32))
    lit = np.maximum(normal @ light, 0)[:, None]
    clay = np.full((size, size, 3), BACKGROUND, dtype=np.float32)
    clay[covered] = np.broadcast_to(CLAY * (0.28 + 0.72 * lit), (len(lit), 3))
    return coloured, clay


def board(
    positions: np.ndarray,
    normals: np.ndarray,
    uvs: np.ndarray,
    faces: np.ndarray,
    texture: np.ndarray,
) -> bytes:
    """Return the bytes of the PNG board: the coloured views, then the same views in clay.

    `texture` is [H, W, 3], floats in 0..1 or 8-bit integers.
    """
    positions = np.asarray(positions, dtype=np.float64)
    normals = np.asarray(normals, dtype=np.float32)
    uvs = np.asarray(uvs, dtype=np.float32)
    faces = np.asarray(faces, dtype=np.int64)
    texture = _reduced(texture)

    coloured, clay = [], []
    for view in VIEWS:
        pictures = render(positions, normals, uvs, faces, texture, view, TILE * OVERSAMPLING)
        for kept, picture in zip((coloured, clay), pictures, strict=True):
            kept.append(_averaged(picture))
    tiles = coloured + clay
    rows = [
        np.concatenate(tiles[start : start + COLUMNS], axis=1)
        for start in range(0, len(tiles), COLUMNS)
    ]
    pixels = (np.concatenate(rows, axis=0).clip(0, 1) * 255).round().astype(np.uint8)
    return _labelled(pixels)


def _reduced(texture: np.ndarray) -> np.ndarray:
    """The texture as floats in 0..1, shrunk to TEXTURE_LIMIT by averaging if it is larger."""
    texture = np.asarray(texture)
    if texture.dtype == np.uint8:
        texture = texture.astype(np.float32) / 255
    texture = texture.astype(np.float32).clip(0, 1)
    if max(texture.shape[:2]) > TEXTURE_LIMIT:
        # Pillow averages 8-bit pictures per channel with its BOX filter, which is an area mean.
        picture = Image.fromarray((texture * 255).round().astype(np.uint8), "RGB")
        picture = picture.resize((TEXTURE_LIMIT, TEXTURE_LIMIT), Image.Resampling.BOX)
        texture = np.asarray(picture, dtype=np.float32) / 255
    return texture


def _sample(texture: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """The colour of the texture at each of `uv` ([N, 2]), between its four nearest texels."""
    height, width = texture.shape[:2]
    x = uv[:, 0] * width - 0.5
    y = uv[:, 1] * height - 0.5
    left, top = np.floor(x), np.floor(y)
    across, down = (x - left)[:, None], (y - top)[:, None]
    left, top = left.astype(np.int64), top.astype(np.int64)
    columns = (np.clip(left, 0, width - 1), np.clip(left + 1, 0, width - 1))
    rows = (np.clip(top, 0, height - 1), np.clip(top + 1, 0, height - 1))
    upper = texture[rows[0], columns[0]] * (1 - across) + texture[rows[0], columns[1]] * across
    lower = texture[rows[1], columns[0]] * (1 - across) + texture[rows[1], columns[1]] * across
    return upper * (1 - down) + lower * down


def _averaged(picture: np.ndarray) -> np.ndarray:
    """A picture reduced by OVERSAMPLING, each pixel the mean of the block it replaces."""
    side = picture.shape[0] // OVERSAMPLING
    blocks = picture.reshape(side, OVERSAMPLING, side, OVERSAMPLING, 3)
    return blocks.mean(axis=(1, 3))


def _unit(vectors: np.ndarray) -> np.ndarray:
    length = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return vectors / np.maximum(length, 1e-12)


def _labelled(pixels: np.ndarray) -> bytes:
    """Write the name of each view in its corner and return the PNG file."""
    image = Image.fromarray(pixels, "RGB")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=20)
    labels = [view.label for view in VIEWS] + [f"{view.label} (clay)" for view in VIEWS]
    for index, label in enumerate(labels):
        corner = (index % COLUMNS * TILE + 10, index // COLUMNS * TILE + 8)
        draw.text(corner, label, fill=(70, 70, 70), font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
