"""One head study: its settings, its cameras, its depth buffers and its drawings.

Everything that depends on the subject (where the head is, the cameras, the windows of the rings
round the features) is in one dictionary, the settings, which `derive.py` writes from the model;
the code holds no coordinate of a subject.

Camera convention: `rot` holds the camera axes as columns (x right, y up, z towards the eye), the
camera looks down -z, the picture is `size` pixels wide with the optical axis in its middle. A
depth is measured along the optical axis, not along the ray.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

# Labels of the faces while the surface is assembled: 0 fills a gap between drawings, a view
# number is a cell drawn in that view, RING + k is a quad of the ring patch of window k.
RING = 1000


class StudyError(Exception):
    """A failure the user can act on: it names the stage and, when there is one, the view."""

    def __init__(self, stage: str, message: str, view: int | None = None) -> None:
        self.stage, self.view = stage, view
        where = stage if view is None else f"{stage}, view {view}"
        super().__init__(f"{where}: {message}")


class Study:
    """The settings of a study, with what its stages read: depth buffers and drawings.

    `depths` maps a view to its depth buffer ([size, size], inf where the ray meets nothing).
    `drawings` maps a (role, view) pair to the file of the drawing the image model made.
    """

    def __init__(
        self,
        settings: dict[str, Any],
        depths: Mapping[int, np.ndarray] | None = None,
        drawings: Mapping[tuple[str, int], Path] | None = None,
    ) -> None:
        self.settings = settings
        self.size: int = settings["size"]
        self.focal: float = settings["focal"]
        self.depths = dict(depths or {})
        self.drawings = dict(drawings or {})
        # The contour traced for each ring window (by its index), in pixels: `rings.insert`
        # writes them, the pictures of the windows show them.
        self.traced: dict[int, np.ndarray] = {}

    def camera(self, view: int | str) -> tuple[np.ndarray, np.ndarray]:
        entry = self.settings["views"][str(view)]
        return np.array(entry["eye"]), np.array(entry["rot"])

    def project(self, view: int | str, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Pixels (x, y) and depths of 3D points in a view."""
        eye, rot = self.camera(view)
        p = (points - eye) @ rot
        half = self.size // 2
        return half + p[:, :2] * [self.focal, -self.focal] / -p[:, 2:], -p[:, 2]

    def lift(self, view: int | str, xy: np.ndarray, depth: np.ndarray) -> np.ndarray:
        """The 3D points seen at pixels `xy`, `depth` away along the optical axis."""
        eye, rot = self.camera(view)
        half = self.size // 2
        rays = np.column_stack([xy[:, 0] - half, half - xy[:, 1], np.full(len(xy), -self.focal)])
        # A pixel where the ray meets nothing (an infinite depth) lifts to no point at all.
        with np.errstate(invalid="ignore"):
            return eye + (rays @ rot.T) * (depth / self.focal)[:, None]

    def depth(self, view: int | str) -> np.ndarray:
        found = self.depths.get(int(view))
        if found is None:
            raise StudyError("read", "no depth buffer: the study was not prepared", int(view))
        return found

    def drawing_path(self, role: str, view: int) -> Path:
        """The file of the drawing of a role for a view."""
        path = self.drawings.get((role, int(view)))
        if path is None:
            raise StudyError("read", f"the {role} drawing is missing", int(view))
        return path


def obj_text(vertices: np.ndarray, faces: Sequence[Sequence[int]]) -> str:
    """The mesh as an OBJ file: `v` and `f` lines only, 8 decimals, 1-based indices."""
    lines = [f"v {x:.8f} {y:.8f} {z:.8f}" for x, y, z in vertices]
    lines += ["f " + " ".join(str(a + 1) for a in p) for p in faces]
    return "\n".join(lines) + "\n"


def read_obj_text(text: str) -> tuple[np.ndarray, list[list[int]]]:
    """The vertices and the 0-based polygons of an OBJ file written by `obj_text`."""
    vertices, faces = [], []
    for line in text.splitlines():
        if line.startswith("v "):
            vertices.append(list(map(float, line.split()[1:])))
        elif line.startswith("f "):
            faces.append([int(x) - 1 for x in line.split()[1:]])
    return np.array(vertices), faces
