"""Settings of a head study derived from the model itself: no coordinate is typed by hand.

The neck comes from the worker's head cut (`head.cut`). Every length is a share of the height of
the head H (top of the head minus the neck); the shares are those of the lab's reference, the
man's head, where they were set by hand.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

SIZE = 1024
# The lens of the reference: a long focal, so the picture is close to a flat projection.
FOCAL_PER_PIXEL = 1910.81005859375 / 1024
# The head fills this share of the half-frame.
FILL = 0.9

# view: (yaw, pitch) in degrees. Yaw 0 looks at the face (the model's front is +Z), negative
# yaws see the side of the head that is on the left of the front picture.
ROUND_VIEWS = {
    6: (0, 0),
    7: (-48.7, 0),
    8: (48.7, 0),
    9: (-90, 0),
    10: (90, 0),
    11: (-135, 5),
    12: (135, 5),
    13: (180, 0),
    14: (0, 88),
}
# Views that only carve the common surface: under the chin, and the crown from behind and from
# the front.
CARVE_ONLY = {15: (0, -48), 16: (180, 63), 17: (0, 58)}
CROWN = (16, 17)
FRONT_VIEW = 6
CONTOUR_VIEWS = (6, 9, 10)


def camera(yaw: float, pitch: float, target: Any, distance: float) -> dict[str, Any]:
    """A camera looking at `target` from `distance` away, turned by a yaw and a pitch."""
    yaw, pitch = math.radians(yaw), math.radians(pitch)
    x = [math.cos(yaw), 0, -math.sin(yaw)]
    z = np.array(
        [math.sin(yaw) * math.cos(pitch), math.sin(pitch), math.cos(yaw) * math.cos(pitch)]
    )
    rot = np.array([x, np.cross(z, x), z]).T
    eye = np.asarray(target) + distance * z
    return {
        "eye": [float(a) for a in eye],
        "rot": [[float(a) for a in row] for row in rot],
        "yaw": math.degrees(yaw),
        "pitch": math.degrees(pitch),
    }


def derive(
    source: str,
    positions: np.ndarray,
    triangles: np.ndarray,
    neck_y: float,
    head_faces: np.ndarray,
) -> dict[str, Any]:
    """The settings of a study of the model `source` (its path, for the record).

    `positions` and `triangles` are the dense model, `head_faces` the triangles of the head as
    the head cut gives them, `neck_y` the height of the neck.
    """
    pts = positions[np.unique(triangles[head_faces])]
    top = float(pts[:, 1].max())
    H = top - neck_y
    above = pts[pts[:, 1] > neck_y]
    cx = float(above[:, 0].min() + above[:, 0].max()) / 2
    cz = float(above[:, 2].min() + above[:, 2].max()) / 2
    centre = np.array([cx, neck_y + 0.467 * H, cz])
    # A beard or a chin hangs lower than the neck: the study reads down to this floor.
    floor = neck_y - 0.235 * H
    # Below the neck only what hangs in front of it belongs to the study, not hair that falls
    # on the shoulders.
    front_z, front_half_width = cz + 0.21 * H, 0.33 * H
    chin = (pts[:, 1] > floor) & (pts[:, 2] > front_z) & (np.abs(pts[:, 0] - cx) < front_half_width)
    kept = pts[(pts[:, 1] > neck_y) | chin]
    focal = FOCAL_PER_PIXEL * SIZE
    reach = float(np.linalg.norm(kept - centre, axis=1).max())
    distance = reach * focal / (FILL * SIZE / 2)

    views = {
        str(i): camera(yaw, pitch, centre, distance)
        for i, (yaw, pitch) in {**ROUND_VIEWS, **CARVE_ONLY}.items()
    }
    for i in CROWN:
        yaw, pitch = CARVE_ONLY[i]
        views[str(i)] = camera(yaw, pitch, [cx, neck_y + 0.61 * H, cz], 0.86 * distance)
        views[str(i)]["hide_below"] = neck_y + 0.034 * H

    step = H / 118
    low = np.array([kept[:, 0].min() - 14 * step, floor, kept[:, 2].min() - 12 * step])
    high = np.array([kept[:, 0].max() + 14 * step, top + 8 * step, kept[:, 2].max() + 12 * step])
    return {
        "source": str(source),
        "size": SIZE,
        "focal": focal,
        "centre": [float(a) for a in centre],
        "head": {"neck": float(neck_y), "top": top, "height": H},
        "views": views,
        "cage_views": sorted(ROUND_VIEWS),
        "contour_views": list(CONTOUR_VIEWS),
        "front_view": FRONT_VIEW,
        "read": {"floor": floor, "min_cos": 0.22, "max_edge": 0.22 * H},
        "carve": {
            "origin": [float(a) for a in low],
            "step": step,
            "shape": [int(n) for n in np.ceil((high - low) / step)],
            "neck": neck_y + 0.015 * H,
            "floor": floor,
            "front_z": front_z,
            "front_x": cx,
            "front_half_width": front_half_width,
            "views": [6, 9, 10, 13, 7, 8, 11, 12, 14, 15, 16, 17],
        },
        "select": {
            "max_distance": 0.025 * H,
            "max_radius": 0.865,
            "min_cos": 0.30,
            "max_edge": 0.15 * H,
            "front_view": FRONT_VIEW,
            "top_view": 14,
            "top_above": neck_y + 0.893 * H,
            "centre_x": cx,
            "centre_z": cz - 0.047 * H,
            "bands": [[42, 6, 6], [64, 7, 8], [122, 9, 10], [145, 11, 12], [181, 13, 13]],
        },
        "links": {"reach": 0.113 * H},
        "rim_vertices": 40,
        "audit": {"min_facing": 0.19 * H},
        "rings": [],
    }


def chin_height(study: Any, face: dict[str, Any] | None) -> float | None:
    """The height just under the chin of a face found on the front view, or None.

    `study` must hold the depth buffer of the front view.
    """
    from scipy import ndimage

    if face is None:
        return None
    front = study.settings["front_view"]
    points = np.array(face["eyes"] + face["mouth"])
    depth = ndimage.map_coordinates(study.depth(front), points[:, ::-1].T, order=1)
    lifted = study.lift(front, points, depth)
    if not np.isfinite(lifted).all():
        return None
    eyes_y, mouth_y = lifted[:2, 1].mean(), lifted[2:, 1].mean()
    # On a face the chin is about as far under the mouth as the mouth is under the eyes.
    return float(eyes_y - 2.3 * (eyes_y - mouth_y))
