"""4x4 transforms of the assembly, as three.js composes them (and as the prototype's browser sent
them to the merge): translation, then rotation (Euler XYZ, degrees), then scale; mirrored along X
by a negative X scale. Written row by row (16 numbers).

Ported from the prototype (`web/js/assemble.js`: `pieceMatrix`).
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def euler_xyz(degrees: Sequence[float]) -> np.ndarray:
    """The rotation of three.js's Euler angles in order XYZ: Rx @ Ry @ Rz."""
    ax, ay, az = np.radians(np.asarray(degrees, dtype=np.float64))
    rx = np.array([[1, 0, 0], [0, np.cos(ax), -np.sin(ax)], [0, np.sin(ax), np.cos(ax)]])
    ry = np.array([[np.cos(ay), 0, np.sin(ay)], [0, 1, 0], [-np.sin(ay), 0, np.cos(ay)]])
    rz = np.array([[np.cos(az), -np.sin(az), 0], [np.sin(az), np.cos(az), 0], [0, 0, 1]])
    return rx @ ry @ rz


def compose(
    position: Sequence[float], rotation: Sequence[float], scale: float, mirror: bool = False
) -> np.ndarray:
    """The 4x4 transform of a piece: uniform `scale`, negative along X when `mirror`."""
    matrix = np.eye(4)
    matrix[:3, :3] = euler_xyz(rotation) * np.array([-scale if mirror else scale, scale, scale])
    matrix[:3, 3] = position
    return matrix


def row_major(matrix: np.ndarray) -> list[float]:
    """The 16 numbers of a 4x4 transform, row by row."""
    return [float(x) for x in np.asarray(matrix, dtype=np.float64).reshape(16)]
