"""Reading the 3D model of a piece: its vertices, their colours, points on its surface.

Conventions are glTF's: metres, Y up, +Z towards the front.

Ported from the prototype (`services/web/pieces.py`: `_bounds`, `_rot`, `_sample`, and the
reading of the one-block model in `placement`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import trimesh

from .colours import vertex_colours
from .keycolour import faces_to_keep

# Below this many vertices, a keyed piece is not trusted to be cleaned: everything is kept.
KEYED_MINIMUM = 100


@dataclass
class PieceGeometry:
    """The vertices of a piece and their box, as the placement sees them.

    For a hair piece drawn on a mannequin, `vertices` are the hair's only, and `mannequin` holds
    the vertices of the mannequin that were removed: the template of the head that takes its
    place. `colours` are per vertex (RGB, 0..1), None without a texture or for a keyed piece
    (whose front view is never drawn).
    """

    vertices: np.ndarray
    low: np.ndarray
    high: np.ndarray
    colours: np.ndarray | None = None
    mannequin: np.ndarray | None = None

    def rebox(self) -> None:
        self.low, self.high = self.vertices.min(0), self.vertices.max(0)


def load_mesh(path: Path) -> trimesh.Trimesh:
    """All the meshes of a GLB as one, placed by the file's own node transforms."""
    return trimesh.load(path, force="mesh", process=False)


def load_piece(path: Path, key: str | None = None, cutout: Path | None = None) -> PieceGeometry:
    """The vertices of a piece; for a keyed hair piece, the hair's and the mannequin's apart."""
    mesh = load_mesh(path)
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    mannequin = None
    if key:
        keep = faces_to_keep(mesh, key, cutout)
        kept = np.unique(np.asarray(mesh.faces)[keep])
        gone = np.unique(np.asarray(mesh.faces)[~keep])
        if len(kept) > KEYED_MINIMUM:
            mannequin = vertices[gone] if len(gone) > KEYED_MINIMUM else None
            vertices = vertices[kept]
    if mannequin is not None:
        return PieceGeometry(vertices, vertices.min(0), vertices.max(0), mannequin=mannequin)
    colours = None if key else vertex_colours(mesh)
    return PieceGeometry(vertices, vertices.min(0), vertices.max(0), colours=colours)


def rotate_yaw(points: np.ndarray, yaw: float) -> np.ndarray:
    """Turn points about the vertical axis by `yaw` degrees, in the sense of three.js's
    `rotation.y` (and of a glTF rotation about +Y)."""
    cos, sin = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    out = points.copy()
    out[:, 0] = points[:, 0] * cos + points[:, 2] * sin
    out[:, 2] = -points[:, 0] * sin + points[:, 2] * cos
    return out


def sample_surface(path: Path, count: int, yaw: float = 0.0) -> np.ndarray:
    """`count` points on the surface of a model, turned by `yaw` degrees.

    The seed is fixed: the same files give the same placement from one call to the next.
    """
    points, _ = trimesh.sample.sample_surface(load_mesh(path), count, seed=0)
    points = np.asarray(points, dtype=np.float64)
    return rotate_yaw(points, yaw) if yaw else points


def scene_vertices(path: Path) -> np.ndarray:
    """Every vertex of a GLB, placed by the node that holds it."""
    scene = trimesh.load(path, force="scene", process=False)
    return np.vstack(
        [
            trimesh.transform_points(np.asarray(scene.geometry[name].vertices), transform)
            for transform, name in (scene.graph[node] for node in scene.graph.nodes_geometry)
        ]
    )
