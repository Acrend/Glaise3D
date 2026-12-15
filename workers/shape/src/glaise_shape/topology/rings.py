"""Closed rings of quads round a feature (an eye, a nostril, the mouth, an ear).

Each ring starts from a window: a view, a centre and two half-axes in pixels, a tilt, the size
of the grid in the middle and the scales of the rings round it. The dark contour drawn by the
image model inside the window is traced; where it is faint the ellipse of the window is used.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import shapely as sh
from PIL import Image, ImageDraw
from scipy import ndimage

from .atlas import Atlas
from .study import RING, Study, StudyError

norm = np.linalg.norm
# The colour the traced contour is drawn with on the drawing (see `insert`).
TRACED = (190, 50, 24)


def read_curve(
    picture: Any, centre: np.ndarray, axes: list[float], angle: float, n: int
) -> np.ndarray:
    """`n` points of the strongest closed contour near the ellipse, evenly spaced along it."""
    # Radial samples have to agree with their neighbours. A faint or missing arc falls back to
    # the ellipse of the window. Only the strongest ring is traced.
    g = np.asarray(picture.convert("L"), dtype=float)
    strength = np.maximum(0, ndimage.gaussian_filter(g, 6) - g)
    t = np.linspace(0, 2 * np.pi, 8 * n, endpoint=False)
    r = np.linspace(0.7, 1.3, 101)
    c, s = np.cos(angle), np.sin(angle)
    rays = (np.array([np.cos(t), np.sin(t)]).T * axes) @ np.array([[c, s], [-s, c]])
    xy = centre + rays[:, None, :] * r[None, :, None]
    score = ndimage.map_coordinates(strength, xy.transpose(2, 0, 1)[::-1], order=1)
    score = ndimage.gaussian_filter(score, (2, 1), mode=("wrap", "nearest")) - 390 * (r - 1) ** 2
    radius = ndimage.gaussian_filter1d(r[score.argmax(1)], 4, mode="wrap")
    pts = rays * radius[:, None]
    # Even arc length prevents crowding at the ends of elongated eyes.
    arc = np.r_[0, np.cumsum(norm(np.roll(pts, -1, axis=0) - pts, axis=1))]
    return np.array([np.interp(np.arange(n) * arc[-1] / n, arc, np.r_[p, p[0]]) for p in pts.T]).T


def core(w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    """The grid of the middle of a patch, and its border, clockwise from the upper left."""
    grid = np.arange((w + 1) * (h + 1)).reshape(h + 1, w + 1)
    boundary = np.r_[grid[0, :-1], grid[:-1, -1], grid[-1, :0:-1], grid[:0:-1, 0]]
    return grid, boundary


def harmonic_fill(flat: np.ndarray, inside: np.ndarray, w: int) -> None:
    """Place the inner points of the grid at the mean of their four neighbours, in place."""
    for _ in range(90):
        flat[inside] = sum(flat[inside + d] for d in (-1, 1, -w - 1, w + 1)) * 0.25


def patch(
    study: Study, atlas: Atlas, k: int, window: dict[str, Any], picture: Any
) -> tuple[np.ndarray, np.ndarray, list[list[int]], Any, np.ndarray]:
    """The ring patch of window `k`: its 3D points, their disk coordinates, its quads, its border
    on the disk, and the traced contour in pixels."""
    view = window["view"]
    name = window.get("name", "")
    centre = np.array(window["centre"])
    rx, ry = window["axes"]
    w, h = window["grid"]
    scales = window["scales"]
    tilt = np.deg2rad(window["tilt"])
    n = 2 * (w + h)
    line = read_curve(picture, centre, [rx, ry], tilt, n)
    line = np.roll(line, w + h // 2, axis=0)
    grid, boundary = core(w, h)
    # Start at the upper left of the patch. A harmonic fill of the middle gives an ordinary
    # grid, avoiding a triangle fan and a high-degree pole.
    flat = np.zeros((grid.size, 2))
    flat[boundary] = line * scales[0]
    inside = grid[1:-1, 1:-1].ravel()
    harmonic_fill(flat, inside, w)
    xy = centre + np.vstack([flat] + [line * r for r in scales[1:]])
    depth = ndimage.map_coordinates(study.depth(view), xy[:, ::-1].T, order=1)
    if not np.isfinite(depth).all():
        raise StudyError(
            "rings", f"the window of ring {k} ({name}) leaves the model: move or shrink it", view
        )
    points = study.lift(view, xy, depth)
    uv, _ = atlas.locate(points)
    # Map the small chart as an affine patch to keep the rings nested at concavities. The 3D
    # points stay on the original camera rays. The inner contour is kept convex even if the
    # drawn outline bends inwards.
    a = np.column_stack([xy - centre, np.ones(len(xy))])
    transform = np.linalg.lstsq(a, uv, rcond=None)[0]
    t = np.arctan2(-h, -w) + 2 * np.pi * np.arange(n) / n
    turn = np.array([[np.cos(tilt), np.sin(tilt)], [-np.sin(tilt), np.cos(tilt)]])
    ellipse = (np.array([np.cos(t), np.sin(t)]).T * [rx, ry]) @ turn
    disk = np.zeros_like(flat)
    disk[boundary] = ellipse * scales[0]
    harmonic_fill(disk, inside, w)
    param = np.vstack([disk] + [ellipse * r for r in scales[1:]])
    uv = np.column_stack([param, np.ones(len(xy))]) @ transform
    faces = [[j, j + 1, j + w + 2, j + w + 1] for j in grid[:-1, :-1].ravel()]
    for level in range(len(scales) - 1):
        ring = grid.size + level * n + np.arange(n)
        faces.extend([[boundary[j - 1], ring[j - 1], ring[j], boundary[j]] for j in range(n)])
        boundary = ring
    border = sh.Polygon(uv[boundary])
    if not border.exterior.is_ccw:
        faces = [p[::-1] for p in faces]
    if not all(sh.Polygon(uv[p]).exterior.is_ccw for p in faces):
        raise StudyError(
            "rings",
            f"ring {k} ({name}) folds on the head: its window is too large or off the feature",
            view,
        )
    return points, uv, faces, border, centre + line


def _called(study: Study, k: int) -> str:
    """How a message names a ring: its feature, or its number when it has none."""
    return str(study.settings["rings"][k].get("name") or k)


def insert(
    study: Study,
    atlas: Atlas,
    v: list[Any],
    uv: list[Any],
    faces: list[list[int]],
    labels: list[int],
) -> tuple[list[Any], list[Any], list[list[int]], list[int]]:
    """Replace the cells under each window by its ring patch.

    Each traced contour is drawn on its drawing before the next window of that drawing is read,
    as the lab did: what the next window reads includes it, and the lab's reference depends on
    that. The traced contours are kept in `study.traced`, for the pictures of the windows.
    """
    pictures: dict[Any, Any] = {}
    patches = []
    borders: list[tuple[int, Any]] = []
    for k, window in enumerate(study.settings["rings"]):
        if window.get("disabled"):
            continue
        path = study.drawing_path(window["drawing"], window["view"])
        if path not in pictures:
            with Image.open(path) as opened:
                pictures[path] = opened.convert("RGB")
        points, coords, polys, border, line = patch(study, atlas, k, window, pictures[path])
        for other_k, other in borders:
            if other.intersects(border):
                raise StudyError(
                    "rings",
                    f"the rings {_called(study, other_k)} and {_called(study, k)} overlap: move or "
                    "shrink one of them",
                    window["view"],
                )
        borders.append((k, border))
        patches.append((k, points, coords, polys))
        pen = ImageDraw.Draw(pictures[path])
        pen.line([tuple(a) for a in line] + [tuple(line[0])], TRACED, 2)
        study.traced[k] = line
    if not patches:
        return v, uv, faces, labels
    used = sh.union_all([border for _, border in borders])
    sh.prepare(used)
    keep = [j for j, p in enumerate(faces) if not used.intersects(sh.Polygon([uv[a] for a in p]))]
    faces, labels = [faces[j] for j in keep], [labels[j] for j in keep]
    for k, points, coords, polys in patches:
        start = len(v)
        v.extend(points)
        uv.extend(coords)
        faces.extend([[start + a for a in p] for p in polys])
        labels.extend([RING + k] * len(polys))
    return v, uv, faces, labels
