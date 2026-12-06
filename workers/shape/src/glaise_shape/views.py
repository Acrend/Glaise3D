"""Pictures of a finished model from several sides, gathered on one board.

A 3D model cannot be judged from one picture: a face that looks right from the front may be flat
from the side, and a texture may be fine in front and smeared behind. So every export also writes
a board: the model seen from six sides with its colours, then from the same six sides in plain
clay, where only the shape shows. A person reads it at a glance and a vision model can review it.

The board is drawn here with PyTorch, from what the export already holds in memory, in well under
a second. It is a preview, not a render: an orthographic camera (no perspective, so sizes compare
from one view to the next), one light, the base colour only.

Conventions: positions are in glTF axes, Y up, the front of the model towards +Z. A view is named
by where the camera stands: `azimuth` turns it around the model from the front towards the
model's +X side, `elevation` raises it.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from typing import Any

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
# The textures are reduced to this before they are read: a board has far fewer pixels than a
# texture has texels, and reading a few of them at random would sparkle.
TEXTURE_LIMIT = 1024


def rotation(view: View) -> Any:
    """The 3 x 3 matrix that takes glTF axes to the camera's (x right, y up, z to the camera)."""
    import torch

    azimuth, elevation = math.radians(-view.azimuth), math.radians(view.elevation)
    around_y = torch.tensor(
        [
            [math.cos(azimuth), 0.0, math.sin(azimuth)],
            [0.0, 1.0, 0.0],
            [-math.sin(azimuth), 0.0, math.cos(azimuth)],
        ]
    )
    around_x = torch.tensor(
        [
            [1.0, 0.0, 0.0],
            [0.0, math.cos(elevation), -math.sin(elevation)],
            [0.0, math.sin(elevation), math.cos(elevation)],
        ]
    )
    return around_x @ around_y


def render(
    positions: Any, normals: Any, uvs: Any, faces: Any, texture: Any, view: View, size: int
) -> tuple[Any, Any]:
    """Return the model seen from `view`, coloured and in clay: two [size, size, 3] pictures.

    `positions` and `normals` are [V, 3] in glTF axes, `uvs` [V, 2], `faces` [F, 3], and
    `texture` is the base colour, [H, W, 3] in 0..1 with row 0 at v = 0.
    """
    import torch
    import torch.nn.functional as F

    device = positions.device
    turn = rotation(view).to(device)
    low, high = positions.min(dim=0).values, positions.max(dim=0).values
    centre = (low + high) / 2
    # The same scale for every view: the sphere around the model fits in the tile.
    radius = (positions - centre).norm(dim=1).max().clamp(min=1e-9)
    seen = (positions - centre) @ turn.T / (radius * (1 + MARGIN))  # within -1..1
    xy = torch.stack([seen[:, 0], -seen[:, 1]], dim=1) / 2 + 0.5  # y grows downwards in a picture

    face_map, weight_map = rasterise_view(xy, -seen[:, 2], faces, size)
    covered = face_map >= 0
    corners = faces.long()[face_map[covered]]  # [N, 3]
    weights = weight_map[covered].unsqueeze(-1)  # [N, 3, 1]
    normal = F.normalize((normals[corners] * weights).sum(dim=1) @ turn.T, dim=1)
    uv = (uvs[corners] * weights).sum(dim=1)

    # The colour of the texture at each drawn pixel, between its four nearest texels.
    grid = (uv * 2 - 1).reshape(1, 1, -1, 2)
    image = texture.permute(2, 0, 1).unsqueeze(0)
    colour = F.grid_sample(image, grid, mode="bilinear", align_corners=False)
    colour = colour.reshape(3, -1).T

    # Coloured: lit from the camera, softly, so that the colours stay those of the texture.
    facing = normal[:, 2].clamp(min=0).unsqueeze(1)
    coloured = torch.full((size, size, 3), BACKGROUND, device=device)
    coloured[covered] = colour * (0.62 + 0.38 * facing)
    # Clay: one light from above and the side, so that the relief reads.
    light = F.normalize(torch.tensor(CLAY_LIGHT, device=device), dim=0)
    lit = (normal @ light).clamp(min=0).unsqueeze(1)
    clay = torch.full((size, size, 3), BACKGROUND, device=device)
    clay[covered] = (CLAY * (0.28 + 0.72 * lit)).expand(-1, 3)
    return coloured, clay


def board(positions: Any, normals: Any, uvs: Any, faces: Any, texture: Any) -> bytes:
    """Return the bytes of the PNG board: the coloured views, then the same views in clay."""
    import torch
    import torch.nn.functional as F

    positions, normals, uvs = positions.float(), normals.float(), uvs.float()
    texture = texture.float().clamp(0, 1)
    if max(texture.shape[:2]) > TEXTURE_LIMIT:
        reduced = F.interpolate(
            texture.permute(2, 0, 1).unsqueeze(0), size=(TEXTURE_LIMIT, TEXTURE_LIMIT), mode="area"
        )
        texture = reduced.squeeze(0).permute(1, 2, 0)

    coloured, clay = [], []
    for view in VIEWS:
        pictures = render(positions, normals, uvs, faces, texture, view, TILE * OVERSAMPLING)
        for kept, picture in zip((coloured, clay), pictures, strict=True):
            reduced = F.avg_pool2d(picture.permute(2, 0, 1).unsqueeze(0), OVERSAMPLING)
            kept.append(reduced.squeeze(0).permute(1, 2, 0))
    tiles = coloured + clay
    rows = [
        torch.cat(tiles[start : start + COLUMNS], dim=1) for start in range(0, len(tiles), COLUMNS)
    ]
    pixels = (torch.cat(rows, dim=0).clamp(0, 1) * 255).round().byte().cpu().numpy()
    return _labelled(pixels)


def _labelled(pixels: Any) -> bytes:
    """Write the name of each view in its corner and return the PNG file."""
    from PIL import Image, ImageDraw, ImageFont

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
