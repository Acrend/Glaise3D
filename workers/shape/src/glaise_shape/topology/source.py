"""The dense model the study follows: every triangle of the GLB, with its seams welded.

The study reads the model three ways: as the cameras see it (`views.py`), as the closest point
to a vertex that is fitted onto it, and as the distance that measures the result. The last two
are answered by libigl's tree of bounding boxes.
"""

from __future__ import annotations

import numpy as np

from .. import glb


class Source:
    """A triangle mesh, and the closest points on it."""

    def __init__(self, positions: np.ndarray, triangles: np.ndarray) -> None:
        import igl

        self.positions = np.ascontiguousarray(positions, dtype=np.float64)
        self.triangles = np.ascontiguousarray(triangles, dtype=np.int64)
        self._tree = igl.AABB()
        self._tree.init(self.positions, self.triangles)

    def _query(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        squared, _, closest = self._tree.squared_distance(
            self.positions, self.triangles, np.ascontiguousarray(points, dtype=np.float64)
        )
        return np.asarray(squared), np.asarray(closest)

    def closest(self, points: np.ndarray) -> np.ndarray:
        """The point of the mesh nearest to each of `points` ([N, 3])."""
        return self._query(points)[1]

    def distance(self, points: np.ndarray) -> np.ndarray:
        """How far each of `points` is from the mesh."""
        return np.sqrt(self._query(points)[0])


def welded(positions: np.ndarray, triangles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The mesh with the points the UV layout split joined again, and without the triangles that
    have no area or repeat another one: one surface, as the head cut and the cameras need it."""
    import trimesh

    mesh = trimesh.Trimesh(np.asarray(positions, dtype=np.float64), triangles, process=False)
    diagonal = float(np.linalg.norm(mesh.bounds[1] - mesh.bounds[0]))
    if not np.isfinite(diagonal) or diagonal <= 0:
        raise ValueError("the model is empty or flat")
    # Points closer than a millionth of the model are one point.
    mesh.merge_vertices(digits_vertex=int(-np.log10(diagonal * 1e-6)))
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.update_faces(mesh.unique_faces())
    mesh.remove_unreferenced_vertices()
    return np.asarray(mesh.vertices, dtype=np.float64), np.asarray(mesh.faces, dtype=np.int64)


def from_glb(model: glb.Decoded) -> Source:
    return Source(*welded(model.positions, model.triangles))
