"""Render UltraTex's normal views and bake its painted views onto the original UV layout.

UltraTex's world is Z up: glTF (x, y, z) becomes world (x, -z, y) after framing. The six
camera-to-world poses use OpenGL axes (right, up, back). They look from -Y, -X, +Y, +X, +Z
and -Z at distance 1.67. Both focal lengths scale from 6400 pixels at 4096 and the principal
point is at the centre. Images have x right and y down. World normals are stored as
round((n + 1) / 2 * 255) with Z negated, binary alpha, and transparent black outside the mesh.
Arrays are in view order. The canvas order in `ultratex.py` is [0, 1, 3 / 2, 4, 5].

Ported from the local prototype's make_gbuffers.py and bake_views.py of 2026-12-06.
See `ultratex.py` for inference and ADR 0049 for the repaint task.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
from PIL import Image

from .camera import Drawing, draw
from .rasterise import interpolate, rasterise_uv
from .reproject import match_palette

if TYPE_CHECKING:
    from torch import Tensor

VIEW_SIZE = 2048
DISTANCE = 1.67
FOCAL_AT_4096 = 6400.0
RADIUS = 0.5
REFERENCE_FILL = 0.8
DEPTH_TOLERANCE = 0.006
ANGLE_POWER = 3.0
EDGE_PIXELS = 6
DEPTH_JUMP = 0.02
SURE = 0.5
TEXEL_CHUNK = 1 << 18

# Per view: the right, up and back axes. The eye is on the back axis.
_AXES = (
    ((1, 0, 0), (0, 0, 1), (0, -1, 0)),
    ((0, -1, 0), (0, 0, 1), (-1, 0, 0)),
    ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
    ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
    ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    ((-1, 0, 0), (0, 1, 0), (0, 0, -1)),
)


@dataclass(frozen=True)
class Frame:
    """The Y rotation, bounding box centre after rotation, and scale in glTF axes."""

    turn: float
    centre: tuple[float, float, float]
    scale: float


def _turn(points: Tensor, angle: float) -> Tensor:
    import torch

    c, s = math.cos(angle), math.sin(angle)
    x, y, z = points.unbind(dim=-1)
    return torch.stack((c * x + s * z, y, c * z - s * x), dim=-1)


def _z_up(points: Tensor) -> Tensor:
    import torch

    x, y, z = points.unbind(dim=-1)
    return torch.stack((x, -z, y), dim=-1)


def frame_for(positions: Tensor, azimuth: float) -> Frame:
    """Face the picture's camera, in radians from glTF +Z towards +X, then fit the radius."""
    if not len(positions):
        raise ValueError("The mesh must have vertices to frame it.")
    turn = -azimuth
    turned = _turn(positions, turn)
    centre = (turned.amin(dim=0) + turned.amax(dim=0)) / 2
    radius = float((turned - centre).norm(dim=1).max())
    if not math.isfinite(radius) or radius <= 0:
        raise ValueError("The mesh must have a finite, positive bounding radius.")
    x, y, z = centre.tolist()
    return Frame(turn, (x, y, z), RADIUS / radius)


def to_world(points: Tensor, frame: Frame) -> Tensor:
    """Turn, centre and scale glTF points, then return them in UltraTex's Z-up world."""
    centred = _turn(points, frame.turn) - points.new_tensor(frame.centre)
    return _z_up(centred * frame.scale)


def poses() -> Tensor:
    """The six camera-to-world matrices, [6, 3, 4], on the CPU."""
    import torch

    rotation = torch.tensor(_AXES, dtype=torch.float32).transpose(1, 2)
    return torch.cat((rotation, rotation[..., 2:3] * DISTANCE), dim=-1)


def _camera_coordinates(points: Tensor, pose: Tensor, size: int) -> tuple[Tensor, Tensor]:
    """Return rightward and downward focal offsets, and forward depth, before division."""
    camera = (points - pose[:, 3]) @ pose[:, :3]
    focal = FOCAL_AT_4096 * size / 4096
    return camera[:, :2] * camera.new_tensor((focal / size, -focal / size)), -camera[:, 2]


def project(world_points: Tensor, view: int, size: int) -> tuple[Tensor, Tensor]:
    """Return normalized (x right, y down) image coordinates and positive forward depth."""
    pose = poses()[view].to(world_points)
    return _project(world_points, pose, size)


def _project(points: Tensor, pose: Tensor, size: int) -> tuple[Tensor, Tensor]:
    xy, depth = _camera_coordinates(points, pose, size)
    return xy / depth[:, None] + 0.5, depth


def _draw(world: Tensor, faces: Tensor, pose: Tensor, size: int) -> Drawing:
    import torch

    xy, depth = _camera_coordinates(world, pose, size)
    # Camera.draw divides clip xyz by w. Use -1/depth for visibility: it is linear across
    # the projected triangle and increases with distance. Clip Y points up.
    clip = torch.stack((2 * xy[:, 0], -2 * xy[:, 1], -torch.ones_like(depth), depth), dim=1)
    return draw(clip, faces, size)


def render_normals(
    positions: Tensor, normals: Tensor, faces: Tensor, frame: Frame, size: int = VIEW_SIZE
) -> np.ndarray:
    """Return [6, size, size, 4] uint8 in the bump_normal_world convention."""
    import torch
    import torch.nn.functional as F

    world = to_world(positions.float(), frame)
    directions = _z_up(_turn(normals.float(), frame.turn))
    result = np.empty((len(_AXES), size, size, 4), dtype=np.uint8)
    for view, pose in enumerate(poses().to(world)):
        drawing = _draw(world, faces, pose, size)
        mask = drawing.covered
        pixels = torch.zeros((size, size, 4), dtype=torch.uint8, device=world.device)
        normal = interpolate(directions, faces, drawing.face, drawing.weights)
        normal = F.normalize(normal, dim=1)
        point = interpolate(world, faces, drawing.face, drawing.weights)
        # Flip back-facing normals seen through openings. UltraTex was trained on closed meshes.
        away = (normal * (pose[:, 3] - point)).sum(dim=1, keepdim=True) < 0
        normal = torch.where(away, -normal, normal)
        normal[:, 2].neg_()
        rgb = ((normal + 1) * 127.5).round().clamp(0, 255).to(torch.uint8)
        pixels[mask] = torch.cat((rgb, torch.full_like(rgb[:, :1], 255)), dim=1)
        result[view] = pixels.cpu().numpy()
    return result


def reference(cut_out: Image.Image) -> Image.Image:
    """Crop to the subject and centre it in a transparent square at its original resolution."""
    rgba = cut_out.convert("RGBA")
    bounds = rgba.getchannel("A").getbbox()
    if bounds is None:
        raise ValueError("The reference picture must have a visible subject.")
    cropped = rgba.crop(bounds)
    width, height = cropped.size
    side = round(max(width, height) / REFERENCE_FILL)
    canvas = Image.new("RGBA", (side, side))
    canvas.alpha_composite(cropped, ((side - width) // 2, (side - height) // 2))
    return canvas


@dataclass
class Bake:
    """Painted colours [N, C] in 0..1 and confidence sums [N], in covered texel order."""

    colours: Tensor
    weights: Tensor


def _edge_ramp(mask: Tensor, depth: Tensor) -> Tensor:
    """The prototype's Euclidean edge distance, computed by OpenCV on the CPU."""
    import cv2
    import torch

    jump = torch.zeros_like(mask)
    vertical = mask[1:] & mask[:-1] & ((depth[1:] - depth[:-1]).abs() > DEPTH_JUMP)
    horizontal = mask[:, 1:] & mask[:, :-1] & ((depth[:, 1:] - depth[:, :-1]).abs() > DEPTH_JUMP)
    jump[1:] |= vertical
    jump[:-1] |= vertical
    jump[:, 1:] |= horizontal
    jump[:, :-1] |= horizontal
    solid = (mask & ~jump).to(device="cpu", dtype=torch.uint8).numpy()
    distance = cv2.distanceTransform(solid, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    return torch.from_numpy(distance).to(depth).div_(EDGE_PIXELS).clamp_(max=1)


def _image_tensor(image: np.ndarray | Tensor, device: Any) -> Tensor:
    """An HWC image in grid_sample's NCHW layout, scaled if given as bytes."""
    import torch

    pixels = torch.tensor(image, device=device) if isinstance(image, np.ndarray) else image
    values = pixels.to(device=device, dtype=torch.float32)
    if pixels.dtype == torch.uint8:
        values.div_(255)
    return values.permute(2, 0, 1).unsqueeze(0)


def _sample(image: Tensor, xy: Tensor) -> Tensor:
    import torch.nn.functional as F

    grid = (xy * 2 - 1).reshape(1, 1, -1, 2)
    return F.grid_sample(image, grid, padding_mode="border", align_corners=False)[0, :, 0].T


def _uv_chunks(
    values: Tensor, faces: Tensor, face_map: Tensor, weight_map: Tensor
) -> Iterator[Tensor]:
    """Interpolate UV raster attributes in bounded batches and row-major order."""
    flat_faces, flat_weights = face_map.flatten(), weight_map.reshape(-1, 3)
    for start in range(0, flat_faces.numel(), TEXEL_CHUNK):
        part = slice(start, start + TEXEL_CHUNK)
        yield interpolate(values, faces, flat_faces[part], flat_weights[part])


def sample_texture(
    texture: np.ndarray | Tensor, uvs: Tensor, faces: Tensor, face_map: Tensor, weight_map: Tensor
) -> Tensor:
    """Sample an HWC texture (uint8 or float 0..1) at bake's covered texels, yielding [N, C]."""
    image = _image_tensor(texture, uvs.device)
    colours = image.new_empty((int((face_map >= 0).sum()), image.shape[1]))
    start = 0
    for xy in _uv_chunks(uvs.float(), faces, face_map, weight_map):
        colours[start : start + len(xy)] = _sample(image, xy)
        start += len(xy)
    return colours


def _accumulate(
    result: Bake,
    texels: Tensor,
    drawing: Drawing,
    image: Tensor,
    pose: Tensor,
    size: int,
) -> None:
    import torch.nn.functional as F

    mask = drawing.covered
    depth = -drawing.depth.reciprocal()
    ramp = _edge_ramp(mask, depth)
    for start in range(0, len(texels), TEXEL_CHUNK):
        part = slice(start, start + TEXEL_CHUNK)
        point, normal = texels[part].split(3, dim=1)
        xy, z = _project(point, pose, size)
        pixel = (xy * size).floor().long()
        inside = ((pixel >= 0) & (pixel < size)).all(dim=1)
        x, y = pixel.clamp_(0, size - 1).unbind(dim=1)
        visible = inside & mask[y, x] & ((depth[y, x] - z).abs() < DEPTH_TOLERANCE)
        facing = (normal * F.normalize(pose[:, 3] - point, dim=1)).sum(dim=1)
        weights = visible * facing.clamp(0, 1).pow(ANGLE_POWER) * ramp[y, x]
        hit = weights > 0
        colours = result.colours[part]
        colours[hit] += _sample(image, xy[hit]) * weights[hit, None]
        result.weights[part] += weights


def bake(
    positions: Tensor,
    normals: Tensor,
    faces: Tensor,
    uvs: Tensor,
    frame: Frame,
    views: np.ndarray,
    texture_size: int,
    depth_size: int = VIEW_SIZE,
) -> tuple[Bake, Tensor, Tensor]:
    """Bake [6, R, R, C] byte views and return the covered colours and the UV raster maps."""
    import torch
    import torch.nn.functional as F

    if views.ndim != 4 or views.shape[0] != len(_AXES) or views.shape[1] != views.shape[2]:
        raise ValueError("The bake needs six square painted views.")
    with torch.no_grad():
        world = to_world(positions.float(), frame)
        directions = _z_up(_turn(normals.float(), frame.turn))
        face_map, weight_map = rasterise_uv(uvs, faces, texture_size)
        count = int((face_map >= 0).sum())
        texels = world.new_empty((count, 6))
        attributes = torch.cat((world, directions), dim=1)
        start = 0
        for chunk in _uv_chunks(attributes, faces, face_map, weight_map):
            chunk[:, 3:] = F.normalize(chunk[:, 3:], dim=1)
            texels[start : start + len(chunk)] = chunk
            start += len(chunk)

        result = Bake(world.new_zeros((count, views.shape[-1])), world.new_zeros(count))
        for view, pose in enumerate(poses().to(world)):
            image = _image_tensor(views[view], world.device)
            _accumulate(
                result, texels, _draw(world, faces, pose, depth_size), image, pose, depth_size
            )
        denominator = result.weights.masked_fill(result.weights == 0, 1)
        result.colours.div_(denominator[:, None])
    return result, face_map, weight_map


def combine(own: Tensor, bake: Bake, tone: bool) -> Tensor:
    """Blend painted colours by confidence, with optional palette matching for the fallback."""
    rest = match_palette(own, bake.colours, bake.weights > SURE) if tone else own
    share = (bake.weights / SURE).clamp(max=1)
    return rest.lerp(bake.colours, share[:, None])
