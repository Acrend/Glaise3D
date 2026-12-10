"""The eyelids of a redrawn head, smoothed before the picture is laid onto it (ADR 0062).

TRELLIS.2 and Pixal3D model the eyelashes and the eyelids as thin ridges of relief around each
eye. The redrawn head (`head.py`) is laid onto that relief: its painted lashes fall beside the
ridges, and the eye looks damaged from close and from the side. So, before the projection:

1. `find`: a face detector (YuNet) finds the face in the redrawn picture: both eyes and the tip
   of the nose, in the frame of the head's camera;
2. `weights`: each vertex gets a weight, 1 near an eye and fading to 0 at the edge of an
   elliptic window around it, as the head's camera sees it. A vertex nearer the camera than the
   tip of the nose is not an eye (a hat brim, a visor, a lock of hair) and keeps 0; so does one
   hidden behind the visible surface, and one that touches the body (the seam of the neck);
3. `smooth`: a weighted Laplacian smoothing moves the weighted vertices, on the points the UV
   layout split welded together, and turns their normals by what the smoothing changed;
4. `flatten_normal_map`: the normal map would keep the ridges in the shading of a viewer: under
   the same weights its texels are brought back to the flat normal.

Conventions, those of `camera.py`: the camera sees the model centred and of size 1 ("framed"),
in display axes, which are glTF's; picture coordinates are 0..1, x to the right, y downwards.
"""

from __future__ import annotations

import io
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from . import camera
from .rasterise import interpolate, rasterise_uv

log = logging.getLogger(__name__)

# YuNet (MIT), copied into the image of the worker at a pinned commit of opencv_zoo.
YUNET_FILE = Path("/opt/yunet/face_detection_yunet_2023mar.onnx")
# A face found with a lower score is not trusted: no smoothing. The prototype found the faces of
# five redrawn heads at 0.92 to 0.95.
MIN_SCORE = 0.6
# The window around each eye: half its width along the line of the eyes and half its height
# across it, as shares of the distance between the eyes on the picture. The weight is 1 inside
# FULL_UNTIL of the window and fades to 0 at its edge.
WINDOW_ALONG = 0.46
WINDOW_ACROSS = 0.30
FULL_UNTIL = 0.6
# A vertex counts only if it lies within this distance of the surface the camera sees, in units
# of the framed model: not the back of the head behind the window.
NEAR_SURFACE = 0.02
# The side of the drawing that tells the visible surface, in pixels.
DRAW_SIDE = 512
# The smoothing: each pass moves a vertex this share of the way to the mean of its neighbours,
# times its weight. The passes needed grow with the square of how many edges span the eyelid:
# ((REACH x the distance between the eyes) / the median edge near the eyes)^2, within PASSES.
STEP = 0.5
REACH = 0.3
PASSES = (3, 200)
# The flat normal of a tangent-space normal map, and how far beyond its chart a flattened texel
# is carried (a viewer's filtering reads a little past the edge of a chart).
FLAT = (0.0, 0.0, 1.0)
GROW_TEXELS = 4

# An RGB picture ([H, W, 3] bytes) to the faces found in it: one row per face, in pixels, as
# YuNet gives them: the box (x, y, w, h), the right eye, the left eye, the tip of the nose, the
# two corners of the mouth (x, y each), and the score.
Detector = Callable[[np.ndarray], np.ndarray]


def yunet(path: Path = YUNET_FILE) -> Detector:
    """OpenCV's YuNet as a `Detector`."""
    import cv2

    model = cv2.FaceDetectorYN.create(str(path), "", (320, 320), MIN_SCORE)

    def detect(picture: np.ndarray) -> np.ndarray:
        height, width = picture.shape[:2]
        model.setInputSize((width, height))
        _, faces = model.detect(cv2.cvtColor(np.ascontiguousarray(picture), cv2.COLOR_RGB2BGR))
        return np.zeros((0, 15), dtype=np.float32) if faces is None else faces

    return detect


@dataclass(frozen=True)
class Landmarks:
    """The eyes and the tip of the nose of a face, in picture coordinates (0..1)."""

    eyes: tuple[tuple[float, float], tuple[float, float]]
    nose: tuple[float, float]
    score: float


def find(picture: np.ndarray, detector: Detector) -> Landmarks | None:
    """The best face of `picture` (RGB bytes), or None when none scores `MIN_SCORE`."""
    faces = np.asarray(detector(picture), dtype=np.float64).reshape(-1, 15)
    if len(faces) == 0:
        return None
    best = faces[int(np.argmax(faces[:, 14]))]
    if best[14] < MIN_SCORE:
        return None
    height, width = picture.shape[:2]

    def at(column: int) -> tuple[float, float]:
        return float(best[column]) / width, float(best[column + 1]) / height

    return Landmarks(eyes=(at(4), at(6)), nose=at(8), score=float(best[14]))


@dataclass
class Window:
    """What `weights` found: a weight per vertex, and what the smoothing needs to know."""

    weights: np.ndarray  # [V] 0..1, 0 for every vertex that must not move
    eyes: int  # the eyes kept: 0 when something covers both
    apart: float  # the distance between the eyes, in units of the framed model


def weights(
    vertices: Any,
    triangles: Any,
    head_faces: np.ndarray,
    welded: np.ndarray,
    settings: Any,
    landmarks: Landmarks,
) -> Window | None:
    """The weight of each vertex in the windows of the eyes, seen from the camera `settings`.

    `vertices` [V, 3] are the framed model, `triangles` [F, 3] its triangles (tensors on the
    device that draws), `head_faces` the indices of the head's triangles and `welded` one index
    per distinct point (`head._welded`). Returns None when the face found is not on the head.
    """
    import torch

    device = vertices.device
    settings = torch.as_tensor(settings, dtype=torch.float32, device=device)
    matrix, _ = camera.camera_matrix(settings)
    clip = camera.to_clip(vertices.float(), matrix)
    depth = clip[:, 3]  # the distance along the camera's axis
    head = triangles[torch.from_numpy(head_faces).to(device).long()]
    drawing = camera.draw(clip, head, DRAW_SIDE)
    seen = drawing.interpolate(depth.unsqueeze(1))[..., 0]  # the visible surface's depth
    covered = drawing.covered

    def depth_at(point: tuple[float, float]) -> float | None:
        column = min(DRAW_SIDE - 1, max(0, int(point[0] * DRAW_SIDE)))
        row = min(DRAW_SIDE - 1, max(0, int(point[1] * DRAW_SIDE)))
        return float(seen[row, column]) if bool(covered[row, column]) else None

    nose = depth_at(landmarks.nose)
    if nose is None:
        return None
    # An eye whose visible point lies in front of the nose is covered by something: a hat brim.
    kept = []
    for eye in landmarks.eyes:
        visible = depth_at(eye)
        if visible is not None and visible >= nose:
            kept.append(eye)

    eyes = np.array(landmarks.eyes)
    apart_on_picture = float(np.linalg.norm(eyes[1] - eyes[0]))
    # A picture unit is 2 units of normalised device coordinates; at the depth of the nose, one of
    # those is depth / (zoom x focal) in the framed model.
    focal = 1.0 / math.tan(math.radians(camera.FIELD_OF_VIEW) / 2)
    apart = apart_on_picture * 2 * nose / (math.exp(float(settings[3])) * focal)
    weight = torch.zeros(len(vertices), device=device)
    if not kept or apart_on_picture <= 0:
        return Window(weights=weight.cpu().numpy(), eyes=0, apart=apart)

    ndc = clip[:, :2] / clip[:, 3:4]
    xy = torch.stack([(ndc[:, 0] + 1) / 2, (1 - ndc[:, 1]) / 2], dim=1)
    along = torch.tensor(eyes[1] - eyes[0], dtype=torch.float32, device=device)
    along = along / along.norm()
    across = torch.stack([-along[1], along[0]])
    for eye in kept:
        offset = xy - torch.tensor(eye, dtype=torch.float32, device=device)
        reach = torch.sqrt(
            (offset @ along / (WINDOW_ALONG * apart_on_picture)) ** 2
            + (offset @ across / (WINDOW_ACROSS * apart_on_picture)) ** 2
        )
        fade = ((1 - reach) / (1 - FULL_UNTIL)).clamp(0, 1)
        weight = torch.maximum(weight, fade * fade * (3 - 2 * fade))

    # The guards. On the picture, near the surface it shows, and not in front of the nose.
    inside = (xy >= 0).all(dim=1) & (xy < 1).all(dim=1)
    pixel = (xy.clamp(0, 1 - 1e-6) * DRAW_SIDE).long()
    surface = seen[pixel[:, 1], pixel[:, 0]]
    visible = inside & covered[pixel[:, 1], pixel[:, 0]] & (depth - surface < NEAR_SURFACE)
    weight = weight * (visible & (depth >= nose)).float()
    weights = weight.cpu().numpy()
    # Only a point of the head that no triangle of the body touches: the seam never moves.
    triangles_np = triangles.cpu().numpy()
    body = np.ones(len(triangles_np), dtype=bool)
    body[head_faces] = False
    of_head = np.zeros(int(welded.max()) + 1, dtype=bool)
    of_head[welded[triangles_np[head_faces]].ravel()] = True
    of_head[welded[triangles_np[body]].ravel()] = False
    weights[~of_head[welded]] = 0.0
    return Window(weights=weights, eyes=len(kept), apart=apart)


@dataclass
class Smoothed:
    positions: np.ndarray  # [V, 3] float32, only the weighted vertices moved
    normals: np.ndarray  # [V, 3] float32, only those of the weighted vertices turned
    points: int  # the distinct points moved
    passes: int
    largest_move: float  # the largest move of a point, in the units of `positions`


def smooth(
    positions: np.ndarray,
    normals: np.ndarray,
    triangles: np.ndarray,
    welded: np.ndarray,
    weights: np.ndarray,
    eyes_apart: float,
) -> Smoothed:
    """Smooth the weighted vertices of a mesh, on its welded points.

    `eyes_apart` is the distance between the eyes in the units of `positions`: it sets how many
    passes it takes for the smoothing to reach across an eyelid on this mesh.
    """
    from scipy.sparse import coo_matrix

    count = int(welded.max()) + 1
    points = np.zeros((count, 3))
    points[welded] = positions
    weight = np.zeros(count)
    np.maximum.at(weight, welded, weights)
    moving = np.nonzero(weight > 0)[0]
    if len(moving) == 0:
        return Smoothed(positions.copy(), normals.copy(), 0, 0, 0.0)

    corners = welded[triangles]
    edges = np.concatenate([corners[:, [0, 1]], corners[:, [1, 2]], corners[:, [2, 0]]])
    edges = np.unique(np.sort(edges, axis=1), axis=0)
    edges = edges[edges[:, 0] != edges[:, 1]]
    rows = np.concatenate([edges[:, 0], edges[:, 1]])
    columns = np.concatenate([edges[:, 1], edges[:, 0]])
    neighbours = coo_matrix((np.ones(len(rows)), (rows, columns)), shape=(count, count)).tocsr()
    of_moving = neighbours[moving]
    degree = np.asarray(of_moving.sum(axis=1)).ravel()

    near = (weight[edges[:, 0]] > 0) | (weight[edges[:, 1]] > 0)
    edge = float(np.median(np.linalg.norm(points[edges[near, 0]] - points[edges[near, 1]], axis=1)))
    passes = PASSES[1] if edge <= 0 else math.ceil((REACH * eyes_apart / edge) ** 2)
    passes = min(PASSES[1], max(PASSES[0], passes))

    before = points.copy()
    step = (STEP * weight[moving] / np.maximum(degree, 1))[:, None]
    keep = (1 - STEP * weight[moving])[:, None]
    for _ in range(passes):
        points[moving] = keep * points[moving] + step * (of_moving @ points)

    # Normals: each moved vertex's own normal turned by what the smoothing changed in the normal
    # of its point, so that a normal the export wrote its own way keeps that way elsewhere.
    touching = np.isin(corners, moving).any(axis=1)
    turned = _point_normals(points, corners[touching], count)
    turned -= _point_normals(before, corners[touching], count)
    vertex_moves = weight[welded] > 0
    new_normals = normals.astype(np.float64)
    new_normals[vertex_moves] += turned[welded[vertex_moves]]
    length = np.linalg.norm(new_normals[vertex_moves], axis=1, keepdims=True)
    new_normals[vertex_moves] /= np.maximum(length, 1e-12)

    new_positions = positions.copy()
    new_positions[vertex_moves] = points[welded[vertex_moves]]
    return Smoothed(
        positions=new_positions.astype(np.float32),
        normals=new_normals.astype(np.float32),
        points=len(moving),
        passes=passes,
        largest_move=float(np.linalg.norm(points[moving] - before[moving], axis=1).max()),
    )


def _point_normals(points: np.ndarray, corners: np.ndarray, count: int) -> np.ndarray:
    """The unit normal of each point, from the triangles `corners` around it, area-weighted."""
    a, b, c = (points[corners[:, k]] for k in range(3))
    face = np.cross(b - a, c - a)
    total = np.zeros((count, 3))
    for k in range(3):
        np.add.at(total, corners[:, k], face)
    return total / np.maximum(np.linalg.norm(total, axis=1, keepdims=True), 1e-12)


def flatten_normal_map(
    normal_png: bytes, uvs: np.ndarray, triangles: np.ndarray, weights: np.ndarray, device: Any
) -> bytes:
    """The tangent-space normal map with its texels brought to the flat normal under `weights`."""
    import torch
    import torch.nn.functional as F
    from PIL import Image

    image = Image.open(io.BytesIO(normal_png))
    mode = image.mode
    pixels = np.array(image.convert("RGBA" if "A" in mode else "RGB"))
    height, width = pixels.shape[:2]
    size = max(height, width)
    # Only the triangles that touch a weighted vertex: the others keep their texels.
    chosen = triangles[(weights[triangles] > 0).any(axis=1)]
    if len(chosen) == 0:
        return normal_png
    faces = torch.from_numpy(chosen).to(device).long()
    vertex_weights = torch.from_numpy(weights.astype(np.float32)).to(device).unsqueeze(1)
    face_map, weight_map = rasterise_uv(torch.from_numpy(uvs).to(device).float(), faces, size)
    covered = face_map >= 0
    texel_weight = torch.zeros(size, size, device=device)
    texel_weight[covered] = interpolate(vertex_weights, faces, face_map, weight_map)[:, 0]
    grown = F.max_pool2d(texel_weight[None, None], 2 * GROW_TEXELS + 1, 1, GROW_TEXELS)[0, 0]
    texel_weight = torch.where(covered, texel_weight, grown)
    if (height, width) != (size, size):
        texel_weight = F.interpolate(texel_weight[None, None], (height, width), mode="bilinear")
        texel_weight = texel_weight[0, 0]
    amount = texel_weight.clamp(0, 1).cpu().numpy()[..., None]

    normal = pixels[..., :3].astype(np.float64) / 255 * 2 - 1
    normal = normal + amount * (np.array(FLAT) - normal)
    normal /= np.maximum(np.linalg.norm(normal, axis=-1, keepdims=True), 1e-12)
    flattened = pixels.copy()
    changed = amount[..., 0] > 0
    flattened[..., :3][changed] = np.round((normal[changed] + 1) / 2 * 255).clip(0, 255)
    buffer = io.BytesIO()
    Image.fromarray(flattened, "RGBA" if "A" in mode else "RGB").save(buffer, format="PNG")
    return buffer.getvalue()


@dataclass
class Result:
    positions: np.ndarray
    normals: np.ndarray
    normal_png: bytes | None
    facts: dict[str, Any]


def unchanged(model: Any, reason: str) -> Result:
    """The arrays of `model` as they are, and why nothing was smoothed."""
    facts = {"smoothed": False, "skipped": reason}
    return Result(model.positions, model.normals, model.normal_png, facts)


def smooth_eyes(
    model: Any,
    head_faces: np.ndarray,
    welded: np.ndarray,
    settings: Any,
    picture: np.ndarray,
    detector: Detector,
    device: Any,
) -> Result:
    """Find the eyes on `picture` (the redrawn head, RGB bytes, seen from the camera `settings`)
    and smooth the eyelids of `model` (`glb.Decoded`) under them. The model is never changed in
    place; when nothing is smoothed, its own arrays come back with the reason in the facts."""
    import torch

    landmarks = find(picture, detector)
    if landmarks is None:
        return unchanged(model, "no_face")
    positions = torch.from_numpy(model.positions).to(device).float()
    centre, scale = camera.framing(positions)
    window = weights(
        (positions - centre) * scale,
        torch.from_numpy(model.triangles).to(device).long(),
        head_faces,
        welded,
        settings,
        landmarks,
    )
    if window is None:
        return unchanged(model, "no_face")
    if window.eyes == 0 or not (window.weights > 0).any():
        return unchanged(model, "covered")
    smoothed = smooth(
        model.positions,
        model.normals,
        model.triangles,
        welded,
        window.weights,
        window.apart / scale,
    )
    normal_png = model.normal_png
    if normal_png is not None:
        normal_png = flatten_normal_map(
            normal_png, model.uvs, model.triangles, window.weights, device
        )
    height = float(model.positions[:, 1].max() - model.positions[:, 1].min())
    log.info(
        "eyelids smoothed: %d eyes, %d points, %d passes",
        window.eyes,
        smoothed.points,
        smoothed.passes,
    )
    return Result(
        positions=smoothed.positions,
        normals=smoothed.normals,
        normal_png=normal_png,
        facts={
            "smoothed": True,
            "eyes": window.eyes,
            "vertices": smoothed.points,
            "passes": smoothed.passes,
            "largest_move": round(smoothed.largest_move / height, 5) if height > 0 else 0.0,
            "score": round(landmarks.score, 3),
        },
    )
