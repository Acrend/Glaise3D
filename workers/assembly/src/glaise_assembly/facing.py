"""Turning a piece to face the front, and drawing it seen from the front.

Pieces made apart often come out turned: a head by 20 to 30 degrees, sometimes 45, a body in
profile. Everything that follows (the collar, the sizes, the fit on the picture) assumes pieces
that face +Z, so each piece is turned first.

Ported from the prototype (`services/web/pieces.py`: `vue_de_face`, `lacet`).
"""

from __future__ import annotations

import numpy as np

from .meshes import rotate_yaw

# An RGB image premultiplied by its alpha, and that alpha (both float, 0..1).
View = tuple[np.ndarray, np.ndarray]

# The symmetry search reads at most this many vertices, chosen with a fixed seed.
YAW_SAMPLE = 60000
# Side of the voxel grid the symmetry is measured on.
YAW_GRID = 44
# An orientation must be this much more symmetric than the original one to be chosen.
YAW_GAIN = 0.02


def front_view(vertices: np.ndarray, colours: np.ndarray | None, side: int) -> View:
    """The model seen from the front without perspective, drawn by its vertices (the nearest
    wins), `side` pixels high and cropped to the subject.

    This view, not the picture the model was made from, is what is fitted on the picture of the
    whole character: a 3D model never quite reproduces its picture (a lower hat, a turned head),
    and a size read on the picture would then carry badly to the model. Missing colours are mid
    grey. Holes between vertices are filled twice from at least two of their four neighbours.
    """
    low, high = vertices.min(0), vertices.max(0)
    scale = (side - 1) / max(float(high[1] - low[1]), 1e-9)
    width = int(np.ceil((high[0] - low[0]) * scale)) + 1
    px = np.clip(((vertices[:, 0] - low[0]) * scale).round().astype(int), 0, width - 1)
    py = np.clip(((high[1] - vertices[:, 1]) * scale).round().astype(int), 0, side - 1)
    order = np.argsort(vertices[:, 2], kind="stable")  # back to front: the last written is nearest
    rgb = np.zeros((side, width, 3), dtype=np.float32)
    alpha = np.zeros((side, width), dtype=np.float32)
    if colours is None:
        colours = np.full((len(vertices), 3), 0.5, dtype=np.float32)
    rgb[py[order], px[order]] = colours[order]
    alpha[py[order], px[order]] = 1.0
    for _ in range(2):
        hole = alpha < 0.5
        total, count = np.zeros_like(rgb), np.zeros_like(alpha)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            total += np.roll(rgb * alpha[..., None], (dy, dx), (0, 1))
            count += np.roll(alpha, (dy, dx), (0, 1))
        fill = hole & (count >= 2)
        rgb[fill] = total[fill] / count[fill][:, None]
        alpha[fill] = 1.0
    return rgb * alpha[..., None], alpha


def yaw_to_front(vertices: np.ndarray, span: int = 45, step: int = 3) -> float:
    """The angle (degrees) to turn a piece about the vertical so that it faces the front: the one
    where it is most symmetric left to right, between -`span` and `span` by `step`.

    Symmetry is the overlap (intersection over union) of the voxels of the piece and of their
    mirror image, the mirror shifted by up to five voxels (the plane of symmetry is not always in
    the middle of the box). Returns 0 when no orientation beats the original by 0.02.
    """
    rng = np.random.default_rng(0)
    points = vertices[rng.choice(len(vertices), min(len(vertices), YAW_SAMPLE), replace=False)]
    points = points - (points.min(0) + points.max(0)) / 2
    radius = float(np.linalg.norm(points[:, [0, 2]], axis=1).max()) * 1.02
    n = YAW_GRID
    height = max(float(np.ptp(points[:, 1])), 1e-9)
    y_cells = np.clip(
        ((points[:, 1] - points[:, 1].min()) / height * (n - 1)).astype(int), 0, n - 1
    )

    def symmetry(yaw: float) -> float:
        turned = rotate_yaw(points, yaw)
        x_cells = (turned[:, 0] + radius) / (2 * radius) * (n - 1)
        z_cells = (turned[:, 2] + radius) / (2 * radius) * (n - 1)
        x_cells = np.clip(x_cells.round().astype(int), 0, n - 1)
        z_cells = np.clip(z_cells.round().astype(int), 0, n - 1)
        grid = np.zeros((n, n, n), dtype=bool)
        grid[x_cells, y_cells, z_cells] = True
        mirror = grid[::-1]
        best = 0.0
        for shift in range(-5, 6):
            shifted = np.roll(mirror, shift, 0)
            overlap = float((grid & shifted).sum()) / max(float((grid | shifted).sum()), 1.0)
            best = max(best, overlap)
        return best

    angles = list(range(-span, span + 1, step))
    scores = [symmetry(a) for a in angles]
    best = int(np.argmax(scores))
    if scores[best] - scores[angles.index(0)] < YAW_GAIN:
        return 0.0
    return float(angles[best])
