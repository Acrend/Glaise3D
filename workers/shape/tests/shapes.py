"""Small coloured meshes for the tests of the camera fit and the projection."""

from __future__ import annotations

import torch

# The colour of each side of a box, by the axis it faces (display axes: Y up, front +Z).
SIDE_COLOURS = {
    (0, 1): (0.2, 0.8, 0.2),  # +X green
    (0, -1): (0.9, 0.8, 0.1),  # -X yellow
    (1, 1): (0.95, 0.95, 0.95),  # +Y white
    (1, -1): (0.4, 0.4, 0.4),  # -Y grey
    (2, 1): (0.9, 0.15, 0.1),  # +Z (front) red
    (2, -1): (0.1, 0.2, 0.9),  # -Z (back) blue
}


def box(low, high, cuts: int = 1):
    """An axis-aligned box, each side its own `cuts` x `cuts` grid of quads, facing out.

    Returns (vertices [V, 3], faces [F, 3], colours [V, 3]).
    """
    low, high = torch.tensor(low, dtype=torch.float32), torch.tensor(high, dtype=torch.float32)
    vertices, faces, colours = [], [], []
    for axis in range(3):
        for sign in (1, -1):
            u_axis, v_axis = (axis + 1) % 3, (axis + 2) % 3
            if sign < 0:
                u_axis, v_axis = v_axis, u_axis  # keeps the triangles facing out
            first = len(vertices)
            for j in range(cuts + 1):
                for i in range(cuts + 1):
                    point = low.clone()
                    point[axis] = high[axis] if sign > 0 else low[axis]
                    point[u_axis] = low[u_axis] + (high[u_axis] - low[u_axis]) * i / cuts
                    point[v_axis] = low[v_axis] + (high[v_axis] - low[v_axis]) * j / cuts
                    vertices.append(point)
                    colours.append(SIDE_COLOURS[(axis, sign)])
            for j in range(cuts):
                for i in range(cuts):
                    a = first + j * (cuts + 1) + i
                    faces += [(a, a + 1, a + cuts + 2), (a, a + cuts + 2, a + cuts + 1)]
    return torch.stack(vertices), torch.tensor(faces), torch.tensor(colours)


def joined(*parts):
    """Several (vertices, faces, colours) as one mesh."""
    vertices, faces, colours, offset = [], [], [], 0
    for part_vertices, part_faces, part_colours in parts:
        vertices.append(part_vertices)
        faces.append(part_faces + offset)
        colours.append(part_colours)
        offset += len(part_vertices)
    return torch.cat(vertices), torch.cat(faces), torch.cat(colours)


def figure(cuts: int = 2):
    """A body, a nose on its front and an arm on its +X side: no symmetry, front unlike back.

    Display axes, height 1, centred on the body.
    """
    return joined(
        box((-0.25, -0.5, -0.15), (0.25, 0.5, 0.15), cuts),
        box((-0.06, 0.1, 0.15), (0.06, 0.22, 0.3), cuts),
        box((0.25, 0.0, -0.08), (0.45, 0.12, 0.08), cuts),
    )
