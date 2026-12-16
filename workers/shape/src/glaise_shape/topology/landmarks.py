"""Where the features are, and the ring windows proposed round them.

The face detector of the worker (YuNet, `eyes.py`) finds the eyes, the tip of the nose and the
corners of the mouth on a textured front picture of the head: it does not read a grey render.
Ears are placed on the profiles from the 3D position of the eyes. Every window is then moved to
where the contour drawing is darkest near it, and gets a confidence: a feature hidden by hair or
a visor has no contour, and its ring is proposed disabled instead of invented.

The shares that place and size the windows were measured on one head, the lab's reference: a
human face is the only family this was validated on.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image
from scipy import ndimage

from ..eyes import MIN_SCORE, Detector
from .study import Study

EYE_SCALES = [0.66, 0.84, 1, 1.21, 1.45]
NOSTRIL_SCALES = [0.55, 0.8, 1, 1.32]
MOUTH_SCALES = [0.55, 0.78, 1, 1.22]
EAR_SCALES = [0.45, 0.62, 0.77, 0.9, 1, 1.14]
# Below this a window found no contour of its own: it is proposed disabled.
MIN_CONFIDENCE = 0.42
# The names of the windows, left being the left of the front picture.
NAMES = (
    "left eye",
    "right eye",
    "left nostril",
    "right nostril",
    "mouth",
    "left ear",
    "right ear",
)


def detect_face(picture: Any, detector: Detector) -> dict[str, Any] | None:
    """The best face of an RGB Pillow picture: eyes, nose tip, mouth corners in pixels, or None."""
    faces = np.asarray(detector(np.asarray(picture.convert("RGB"))), dtype=np.float64)
    faces = faces.reshape(-1, 15)
    if not len(faces):
        return None
    best = faces[int(np.argmax(faces[:, 14]))]
    if best[14] < MIN_SCORE:
        return None
    points = best[4:14].reshape(5, 2).astype(float)
    # YuNet names the eyes for the person; here the first is the one on the left of the picture.
    eyes = sorted(points[:2].tolist())
    mouth = sorted(points[3:5].tolist())
    return {"eyes": eyes, "nose": points[2].tolist(), "mouth": mouth, "score": float(best[14])}


def contour_strength(picture: Any) -> np.ndarray:
    """How much darker than its surroundings each pixel is: strokes stand out, shading does not."""
    g = np.asarray(picture.convert("L"), dtype=float)
    return np.maximum(0, ndimage.gaussian_filter(g, 6) - g)


def window_score(
    strength: np.ndarray,
    centre: Any,
    axes: Any,
    tilt: float,
    scale: float = 1.0,
) -> float:
    """How dark the drawing is along the best closed curve near the ellipse of a window."""
    t = np.linspace(0, 2 * np.pi, 96, endpoint=False)
    r = np.linspace(0.7, 1.3, 41) * scale
    c, s = np.cos(np.deg2rad(tilt)), np.sin(np.deg2rad(tilt))
    rays = (np.array([np.cos(t), np.sin(t)]).T * axes) @ np.array([[c, s], [-s, c]])
    xy = np.asarray(centre) + rays[:, None, :] * r[None, :, None]
    score = ndimage.map_coordinates(strength, xy.transpose(2, 0, 1)[::-1], order=1)
    score = ndimage.gaussian_filter(score, (2, 1), mode=("wrap", "nearest"))
    score = score - 390 * (r / scale - 1) ** 2
    return float(score.max(1).mean())


def confidence(strength: np.ndarray, window: dict[str, Any]) -> float:
    """The darkness along a window against the typical darkness of a stroke of its drawing."""
    found = window_score(strength, window["centre"], window["axes"], window["tilt"])
    stroke = float(np.percentile(strength, 99))
    return round(max(0.0, found) / max(stroke, 1e-6), 2)


def settle(strength: np.ndarray, window: dict[str, Any], reach: float = 0.6) -> dict[str, Any]:
    """Move a window, within `reach` of its axes, to where the drawn contour is strongest."""
    rx, ry = window["axes"]
    cx, cy = window["centre"]
    best = (-np.inf, cx, cy)
    for dy in np.arange(-reach * ry, reach * ry + 1, 2):
        for dx in np.arange(-reach * rx, reach * rx + 1, 2):
            # Prefer staying put when the drawing does not say otherwise.
            penalty = 4 * ((dx / rx) ** 2 + (dy / ry) ** 2)
            score = window_score(strength, (cx + dx, cy + dy), (rx, ry), window["tilt"]) - penalty
            if score > best[0]:
                best = (score, cx + dx, cy + dy)
    window["centre"] = [float(best[1]), float(best[2])]
    window["confidence"] = confidence(strength, window)
    if window["confidence"] < MIN_CONFIDENCE:
        window["disabled"] = True
    return window


def face_windows(face: dict[str, Any]) -> list[dict[str, Any]]:
    """Windows of the eyes, the nostrils and the mouth in the front view, from YuNet's points."""
    (ax, ay), (bx, by) = face["eyes"]
    d = float(np.hypot(bx - ax, by - ay))
    lean = float(np.degrees(np.arctan2(by - ay, bx - ax)))
    nx, ny = face["nose"]
    (mx0, my0), (mx1, my1) = face["mouth"]
    width = float(np.hypot(mx1 - mx0, my1 - my0))
    mouth_lean = float(np.degrees(np.arctan2(my1 - my0, mx1 - mx0)))
    front = {"view": 6, "drawing": "contour"}
    eye_axes = [0.273 * d, 0.12 * d]
    nostril_axes = [0.093 * d, 0.04 * d]
    return [
        {"name": "left eye", **front, "centre": [ax, ay + 0.07 * d], "axes": eye_axes,
         "tilt": lean - 5, "grid": [8, 4], "scales": EYE_SCALES},
        {"name": "right eye", **front, "centre": [bx, by + 0.07 * d], "axes": eye_axes,
         "tilt": lean + 5, "grid": [8, 4], "scales": EYE_SCALES},
        {"name": "left nostril", **front, "centre": [nx - 0.2 * d, ny], "axes": nostril_axes,
         "tilt": lean + 28, "grid": [4, 2], "scales": NOSTRIL_SCALES},
        {"name": "right nostril", **front, "centre": [nx + 0.2 * d, ny], "axes": nostril_axes,
         "tilt": lean - 28, "grid": [4, 2], "scales": NOSTRIL_SCALES},
        # The contour drawing misses the mouth: it is read from the detailed front drawing.
        {"name": "mouth", "view": 6, "drawing": "front",
         "centre": [(mx0 + mx1) / 2, (my0 + my1) / 2 + 0.03 * d],
         "axes": [0.52 * width, 0.13 * width], "tilt": mouth_lean, "grid": [10, 4],
         "scales": MOUTH_SCALES},
    ]  # fmt: skip


def ear_windows(study: Study, face: dict[str, Any]) -> list[dict[str, Any]]:
    """Windows of the ears on the two profiles, from where the eyes are in 3D."""
    depth = study.depth(6)
    eyes = np.array(face["eyes"])
    eyes3 = study.lift(6, eyes, ndimage.map_coordinates(depth, eyes[:, ::-1].T, order=1))
    if not np.isfinite(eyes3).all():
        return []
    middle = eyes3.mean(0)
    d3 = float(np.linalg.norm(eyes3[1] - eyes3[0]))
    windows = []
    for name, view, side, tilt in (("left ear", 9, -1, -16), ("right ear", 10, 1, 16)):
        # An ear sits behind the eyes, its middle a little under their line.
        guess = middle + np.array([side * 1.09 * d3, -0.316 * d3, -1.2 * d3])
        (x, y), _ = (a[0] for a in study.project(view, guess[None]))
        to_pixels = study.focal / float(np.linalg.norm(study.camera(view)[0] - guess))
        windows.append({
            "name": name, "view": view, "drawing": "contour", "centre": [float(x), float(y)],
            "axes": [0.265 * d3 * to_pixels, 0.456 * d3 * to_pixels], "tilt": tilt,
            "grid": [6, 8], "scales": EAR_SCALES,
        })  # fmt: skip
    return windows


def propose(
    study: Study, face_picture: Any, detector: Detector
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Ring windows for the study, each settled on its drawing, or [] when no face is found."""
    face = detect_face(face_picture, detector)
    if face is None:
        return [], None
    windows = face_windows(face) + ear_windows(study, face)
    strengths: dict[Any, np.ndarray] = {}
    for window in windows:
        path = study.drawing_path(window["drawing"], window["view"])
        if path not in strengths:
            with Image.open(path) as drawing:
                strengths[path] = contour_strength(drawing)
        settle(strengths[path], window)
        window["axes"] = [round(a, 1) for a in window["axes"]]
        window["centre"] = [round(a, 1) for a in window["centre"]]
        window["tilt"] = round(window["tilt"], 1)
    return windows, face
