"""Which triangles of a mesh can be seen from outside, and the measures of its cleaning.

The surface an export rebuilds is a shell around the raw mesh: an outer skin, and an inner skin
that follows it a voxel or two behind. Nobody ever sees the inner skin, yet it takes half of the
triangles and half of the texture (measured on four exports: 43 to 52 % of the area). Clothes
worn over a body hide surfaces in the same way. `visible_faces` finds what a camera placed
anywhere around the model can see; the export drops the rest.

The cleaning then counts the edges left open and those two triangles wind the same way, and keeps
the largest loose piece whatever share of the surface the user asks to remove.

The prototype measured the settings kept here on its bench: 160 directions, pictures of 2048
pixels for a mesh of 1.5 million triangles, and a mask widened by two rings of neighbours.
"""

from __future__ import annotations

import math
from typing import Any

from .rasterise import rasterise_view

# Cameras all around the model, spread evenly on a sphere.
VIEWS = 160
# Side of the picture each camera takes of a mesh of `REFERENCE_FACES` triangles. A triangle is
# seen when the centre of a pixel falls on it: the pictures grow with the mesh, so that its
# triangles stay about as large on screen, up to `MAX_VIEW_SIZE`.
VIEW_SIZE = 2048
MAX_VIEW_SIZE = 4096
REFERENCE_FACES = 1_500_000
# The seen triangles take their neighbours with them, this many times: narrow hollows (armpits,
# folds) that no camera reaches squarely are not torn open. Counted on the reference mesh; a
# finer mesh takes more rings to cover the same distance.
RINGS = 2
# The model fills this share of the picture, so that nothing is cut at the border.
FILL = 1 / 1.02


def directions(count: int) -> list[tuple[float, float, float]]:
    """`count` unit vectors spread evenly on the sphere (a Fibonacci spiral)."""
    golden = math.pi * (1 + math.sqrt(5))
    found = []
    for index in range(count):
        polar = math.acos(1 - 2 * (index + 0.5) / count)
        around = golden * (index + 0.5)
        found.append(
            (
                math.cos(around) * math.sin(polar),
                math.sin(around) * math.sin(polar),
                math.cos(polar),
            )
        )
    return found


def view_size(face_count: int) -> int:
    """Side of the pictures for a mesh of `face_count` triangles."""
    grown = VIEW_SIZE * math.sqrt(max(face_count, 1) / REFERENCE_FACES)
    return int(min(MAX_VIEW_SIZE, max(VIEW_SIZE, math.ceil(grown / 256) * 256)))


def ring_count(face_count: int) -> int:
    """How many rings of neighbours join the seen triangles of a mesh of `face_count`."""
    return max(RINGS, math.ceil(RINGS * math.sqrt(face_count / REFERENCE_FACES)))


def visible_faces(
    vertices: Any,
    faces: Any,
    views: int = VIEWS,
    size: int | None = None,
    rings: int | None = None,
) -> Any:
    """Return a mask [F]: true for the triangles seen from at least one direction.

    `vertices` is [V, 3] and `faces` [F, 3]. Each direction is a camera without perspective that
    looks at the whole model; a triangle is seen where it is the nearest one at the centre of a
    pixel. The mask is then widened by `rings` rings of neighbouring triangles.
    """
    import torch
    import torch.nn.functional as F

    faces = faces.long()
    size = view_size(len(faces)) if size is None else size
    rings = ring_count(len(faces)) if rings is None else rings
    centre = (vertices.min(dim=0).values + vertices.max(dim=0).values) / 2
    radius = (vertices - centre).norm(dim=1).max().clamp(min=1e-12)
    points = (vertices - centre) / radius * FILL  # inside the unit ball

    seen = torch.zeros(len(faces), dtype=torch.bool, device=vertices.device)
    for direction in directions(views):
        towards = torch.tensor(direction, dtype=points.dtype, device=points.device)
        # Any vector that is not along the direction gives the picture its "up".
        up = (0.0, 1.0, 0.0) if abs(direction[1]) < 0.95 else (1.0, 0.0, 0.0)
        up = torch.tensor(up, dtype=points.dtype, device=points.device)
        right = F.normalize(torch.linalg.cross(up, towards), dim=0)
        above = torch.linalg.cross(towards, right)
        xy = torch.stack([points @ right, points @ above], dim=1) / 2 + 0.5
        # The camera stands on the side the direction points to: what is furthest along it is
        # the nearest to the camera.
        face_map, _ = rasterise_view(xy, -(points @ towards), faces, size)
        drawn = face_map.unique()
        seen[drawn[drawn >= 0]] = True

    for _ in range(rings):
        touched = torch.zeros(len(vertices), dtype=torch.bool, device=vertices.device)
        touched[faces[seen].reshape(-1)] = True
        seen = touched[faces].any(dim=1)
    return seen


def open_edge_count(faces: Any) -> int:
    """How many edges belong to one triangle only: the rim of every opening of the mesh.

    A closed skin has none. `faces` is [F, 3]; vertices that share a position must share an
    index (the mesh before its UV layout splits it along the seams).
    """
    import torch

    faces = faces.long()
    if not len(faces):
        return 0
    edges = torch.cat([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    edges = edges.sort(dim=1).values
    _, uses = torch.unique(edges, dim=0, return_counts=True)
    return int((uses == 1).sum())


def misoriented_edge_count(faces: Any) -> int:
    """How many edges two triangles run along in the same direction.

    Neighbours that agree on which side is outside run along their shared edge in opposite
    directions. Where they do not, a viewer that draws one side only hides one of them. `faces`
    is [F, 3], with shared indices as for `open_edge_count`.
    """
    import torch

    faces = faces.long()
    if not len(faces):
        return 0
    edges = torch.cat([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    _, uses = torch.unique(edges, dim=0, return_counts=True)
    return int((uses > 1).sum())


def loose_piece_limit(face_areas: Any, pieces: Any, limit: float) -> float:
    """The area below which a loose piece is removed, so that the largest piece always stays.

    `face_areas` and `pieces` are [F]: the area of each triangle and the number of its piece.
    A share of the surface can be larger than every piece (64 equal pieces each hold 1.6 % of
    it): the limit then drops to half the largest one, and no piece goes.
    """
    import torch

    if not len(face_areas):
        return limit
    totals = torch.zeros(int(pieces.max()) + 1, dtype=face_areas.dtype, device=face_areas.device)
    totals.index_add_(0, pieces.long(), face_areas)
    return min(limit, float(totals.max()) / 2)
