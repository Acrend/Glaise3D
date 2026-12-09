"""The source picture laid onto the texture, where it sees the surface well.

TRELLIS.2's colours come from a volume of voxels: softer than the picture the model was made
from. The export therefore finds the camera that took the picture (`camera.py`), and copies the
picture's pixels onto the texels it shows squarely. What is seen from behind, at a grazing angle,
hidden, or at the edge of a silhouette keeps the colour of the volume, and the rest of the model
is brought towards the picture's colours so that the copied part does not stand out like a mask.
In every comparison the prototype ran, this step decided the sharpness of textures.

`reproject` is the step as the export runs it. It never fails the export: when the camera does
not fit well enough, or anything goes wrong, the texture is left as it was and the facts say why.

What the prototype also offered and is left out here: the older small-shift alignment, the
local tone transfer, the opposite-hue and brightness checks, the depth-limited closing (all off
by default there), and the views of the back and sides repainted by an image model.

Conventions: positions and normals come in TRELLIS.2's axes and are turned into the display
axes of `camera.py`; pictures are [H, W, C] tensors in 0..1, row 0 at the top.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any

from .align import local_align
from .camera import (
    FAR,
    FIT_SIZE,
    NEAR,
    STARTS,
    Fit,
    Simplify,
    Surface,
    camera_matrix,
    fit_camera,
    framing,
    to_clip,
    to_display,
)

log = logging.getLogger(__name__)

# Side of the drawing the masks are computed on, in pixels. The sizes in pixels below are for it.
PROJECTION_SIZE = 2048
# Below this overlap of the silhouettes the fit is doubtful: the volume's colours are kept, which
# is better than a picture laid askew. The prototype first used 0.90; thin silhouettes (fingers,
# braids, wings) stop around 0.85 to 0.90 while the fit is good.
MIN_IOU = 0.84

# Confidence on the screen: away from the edges of both silhouettes and from depth jumps.
SOLID_ALPHA = 0.9  # the picture counts as solid above this opacity
SOLID_ERODE = 8  # pixels taken off the solid area
# A jump of depth larger than this share of the size of the part drawn (the whole model, or the
# head alone when only the head is projected) is one part in front of another (an ear before a
# bag, an arm before the chest, a strand before the forehead): the picture must not run from one
# to the other.
DEPTH_JUMP = 0.07
DEPTH_RADIUS = 3  # pixels around each pixel where a jump is looked for
EDGE_GROW = 7  # pixels the jumps are widened by
CONFIDENCE_BOX = 13  # side of the box that softens the confidence
# Facing, judged on the screen at the scale of the shape: |cos| of the angle between the surface
# and the line of sight, below the first value the picture gives nothing, above the second all.
FACING = (0.40, 0.75)
# A crease (eyelid, nostril, strand of hair) is at a grazing angle for a few pixels only: it is
# closed over in the facing map, so that the volume's colour does not show as thin dark lines.
CLOSE_RADIUS = 9
FACING_BOX = 5
# Per texel: the point must be within this share of the model's size behind the nearest surface
# to be visible, and must not turn its back to the camera beyond this cosine. About 5 mm on a
# character: a strand of hair 1 cm before the skin hides it. (A fixed normalised device depth of
# 0.0015 was used before: at the camera's distance that let through 12 % of the model's size, and
# the skin behind a strand took the strand's colour.)
DEPTH_TOLERANCE = 0.003
BACK_FACING = -0.3
STRENGTH = 1.0

# Material agreement: where the picture lacks the volume's hue (skin laid over green hair on the
# flank of a strand), the picture is not taken. Projection of the picture's centred colour on the
# volume's, below which the hue counts as lost; the volume's chroma from which it counts, with
# its ramp, per texel and on the screen.
AGREEMENT = 1.0
AGREE_CUT = 0.35
AGREE_TEXEL_CHROMA = (0.05, 0.07)
AGREE_SCREEN_CHROMA = (0.03, 0.05)
INNER_ERODE = 4  # pixels taken off the solid area where colours are compared on the screen
HUE_BOX = 13  # side of the box (applied twice) that compares colours at the scale of a strand

# Local alignment (`align.py`): the model builds eyes and mouth a few pixels away from where they
# are drawn; the picture is moved towards the features the model has built, where both agree.
ALIGN_SHARE = 2  # the features are compared at half the side of the projection

# A subject seen in three-quarter view shows one flank. The picture flipped left to right, fitted
# from the opposite side, gives a roughly symmetric subject its other flank: only where the true
# picture does not see, and only if its own fit holds.
FLIP_MIN_AZIMUTH = 20.0  # degrees: below, the picture is frontal and covers both sides
FLIP_IOU_DROP = 0.08
FLIP_STRENGTH = 0.9

# The rest of the model is brought towards the picture's colours, family of colours by family
# (one global shift would turn hair towards the hue of leather).
PALETTE_FAMILIES = 12
PALETTE_ROUNDS = 12
PALETTE_SURE = 0.8  # texels whose weight is above this teach the shift
PALETTE_MIN_TEXELS = 5_000
PALETTE_SAMPLE = 200_000
PALETTE_MIN_MEMBERS = 50
PALETTE_TEMPERATURE = 0.006
PALETTE_STRENGTH = 0.8
PALETTE_LIMIT = 0.15  # an agreement, not a recolouring
PALETTE_CHUNK = 2_000_000


@dataclass
class Texels:
    """The covered texels of the texture, one row each, in display axes (see `camera.py`)."""

    positions: Any  # [N, 3], centred and scaled as the surface
    normals: Any  # [N, 3]
    colours: Any  # [N, 3], the volume's base colour


@dataclass
class View:
    """What one fitted picture gives: a colour and a weight (0..1) per texel."""

    colours: Any  # [N, 3]
    weights: Any  # [N]
    iou: float  # rounded to 0.001
    azimuth: float  # degrees, rounded to 0.1
    elevation: float  # degrees, rounded to 0.1
    settings: Any  # the camera


def reproject(
    vertices: Any,
    faces: Any,
    uvs: Any,
    texture: Any,
    texel_positions: Any,
    texel_normals: Any,
    texel_colours: Any,
    picture: Any,
    simplify: Simplify | None = None,
    size: int = PROJECTION_SIZE,
    fit_size: int = FIT_SIZE,
    known: Fit | None = None,
    required: bool = False,
) -> tuple[Any, dict[str, Any]]:
    """The base colour of every covered texel after the projection, and the facts of it.

    `vertices` [V, 3], `faces` [F, 3] and `uvs` [V, 2] are the exported mesh in TRELLIS.2's
    axes, `texture` [H, W, 3] its base colour as baked, `texel_*` the position, normal and
    baked colour of each covered texel ([N, 3]), and `picture` the cut-out source picture (a
    Pillow image). `simplify` makes the lighter copy a dense mesh is fitted on (see
    `camera.fit_camera`); the two sizes are those of the drawings, smaller only in the tests.
    `known` is the camera of the picture when the caller has already found it (a repaint does,
    on the same mesh): the search, which takes seconds on a dense mesh, is not run again.
    When the projection fails the baked colours come back unchanged, unless the projection is
    `required`: it is then the whole job of the caller (the head), and the error is raised as it
    is. Either way, the two extras (the mirrored view, the local alignment) are only left out
    when they fail.
    """
    try:
        return _reproject(
            vertices,
            faces,
            uvs,
            texture,
            Texels(texel_positions, texel_normals, texel_colours),
            picture,
            simplify,
            size,
            fit_size,
            known,
        )
    except Exception:  # a failed projection must not lose the export
        if required:
            raise
        log.exception("the source picture could not be projected onto the texture")
        return texel_colours, skipped("error")


def skipped(reason: str) -> dict[str, Any]:
    """The facts of a projection that did not change the texture, and why."""
    return {"accepted": False, "skipped": reason}


def _reproject(
    vertices: Any,
    faces: Any,
    uvs: Any,
    texture: Any,
    baked: Texels,
    picture: Any,
    simplify: Simplify | None,
    size: int,
    fit_size: int,
    known: Fit | None = None,
) -> tuple[Any, dict[str, Any]]:
    import torch

    device = vertices.device
    shown = to_display(vertices)
    centre, scale = framing(shown)
    surface = Surface(
        vertices=((shown - centre) * scale).float().contiguous(),
        faces=faces.long(),
        uvs=uvs.float(),
        texture=texture.float().clamp(0, 1),
    )
    texels = Texels(
        positions=((to_display(baked.positions) - centre) * scale).float(),
        normals=to_display(baked.normals).float(),
        colours=baked.colours.float().clamp(0, 1),
    )
    rgba = picture_tensor(picture, device)

    with torch.no_grad():
        if known is None:
            primary = fit_and_project(surface, rgba, texels, STARTS, simplify, size, fit_size)
        else:
            primary = _view(surface, known, rgba, texels, size)
        facts: dict[str, Any] = {
            "accepted": False,
            "iou": primary.iou,
            "azimuth_degrees": primary.azimuth,
            "elevation_degrees": primary.elevation,
        }
        if primary.iou < MIN_IOU:
            return baked.colours, {**facts, "skipped": "low_overlap"}
        colours, weights = primary.colours, primary.weights
        mirrored = False
        if abs(primary.azimuth) > FLIP_MIN_AZIMUTH:
            colours, weights, mirrored = _add_flipped_view(
                surface, rgba, texels, primary, simplify, size, fit_size
            )
        rest = match_palette(texels.colours, colours, weights > PALETTE_SURE)
        blended = rest * (1 - weights.unsqueeze(1)) + colours * weights.unsqueeze(1)
    return blended, {
        **facts,
        "accepted": True,
        "coverage": round(float((weights > 0.5).float().mean()), 3),
        "mirrored": mirrored,
    }


def _add_flipped_view(
    surface: Surface,
    rgba: Any,
    texels: Texels,
    primary: View,
    simplify: Simplify | None,
    size: int,
    fit_size: int,
) -> tuple[Any, Any, bool]:
    """Blend in the flipped picture where the true one does not see.

    Returns the colours, the weights, and whether the flipped picture was used.
    """
    import torch

    colours, weights = primary.colours, primary.weights
    try:
        starts = ((-float(primary.settings[0]), float(primary.settings[1])),)
        flipped = fit_and_project(surface, rgba.flip(1), texels, starts, simplify, size, fit_size)
    except Exception:  # the flipped view is a bonus: without it, the true view alone
        log.warning("the flipped picture could not be projected", exc_info=True)
        return colours, weights, False
    holds = flipped.iou >= max(MIN_IOU, primary.iou - FLIP_IOU_DROP)
    # A good fit on the same side would be the true picture again, not the other flank.
    if not holds or flipped.azimuth * primary.azimuth >= 0:
        return colours, weights, False
    extra = flipped.weights * FLIP_STRENGTH
    share = (weights / (weights + extra).clamp(min=1e-6)).unsqueeze(1)
    colours = colours * share + flipped.colours * (1 - share)
    return colours, torch.maximum(weights, extra), True


def picture_tensor(picture: Any, device: Any) -> Any:
    """A Pillow picture as an [H, W, 4] tensor in 0..1, row 0 at the top."""
    import numpy as np
    import torch

    pixels = np.asarray(picture.convert("RGBA"), dtype=np.float32) / 255
    return torch.from_numpy(pixels).to(device)


def fit_and_project(
    surface: Surface,
    rgba: Any,
    texels: Texels,
    starts: tuple[tuple[float, float], ...],
    simplify: Simplify | None,
    size: int = PROJECTION_SIZE,
    fit_size: int = FIT_SIZE,
) -> View:
    """Find the camera of one picture, then the colour and weight it gives each texel."""
    return _view(surface, fit_camera(surface, rgba, starts, simplify, fit_size), rgba, texels, size)


def _view(surface: Surface, fit: Fit, rgba: Any, texels: Texels, size: int) -> View:
    """What the picture gives the texels from a camera already found."""
    colours, weights = project(surface, fit, rgba, texels, size)
    return View(
        colours=colours,
        weights=weights,
        iou=round(fit.iou, 3),
        azimuth=round(math.degrees(float(fit.settings[0])), 1),
        elevation=round(math.degrees(float(fit.settings[1])), 1),
        settings=fit.settings,
    )


def project(
    surface: Surface, fit: Fit, rgba: Any, texels: Texels, size: int = PROJECTION_SIZE
) -> tuple[Any, Any]:
    """The picture's colour at every texel, and how much it should count there (0..1).

    The weight is the product of: the confidence on the screen (solid in both silhouettes, away
    from depth jumps), the facing on the screen, the texel's visibility (in the picture, not
    hidden, not turned away), and the material agreement.
    """
    import torch
    import torch.nn.functional as F

    settings = fit.settings
    matrix, eye = camera_matrix(settings)
    drawing = surface.draw(settings, size)
    covered = drawing.covered
    depth = drawing.depth

    def resized(image: Any) -> Any:  # [H, W, C] picture to [size, size, C]
        moved = F.interpolate(image.permute(2, 0, 1).unsqueeze(0), (size, size), mode="bilinear")
        return moved[0].permute(1, 2, 0)

    alpha = resized(rgba[..., 3:])[..., 0]
    solid = ((alpha > SOLID_ALPHA) & covered).float()
    # The jump of depth, a share of the size of the part drawn, in normalised device depth at the
    # camera's distance.
    distance = float(torch.exp(settings[2]))
    jump = float(_device_depth(DEPTH_JUMP * _extent(surface), distance))
    edges = ((_grow(depth, DEPTH_RADIUS) + _grow(-depth, DEPTH_RADIUS)) > jump).float()
    confidence = (1 - _grow(1 - solid, SOLID_ERODE)) * (1 - _grow(edges, EDGE_GROW))
    confidence = _box(confidence, CONFIDENCE_BOX)

    lost_on_screen = None  # the material agreement is skipped when AGREEMENT is 0
    if AGREEMENT > 0:
        inner = 1 - _grow(1 - solid, INNER_ERODE)
        lost_on_screen = _hue_lost_on_screen(resized(rgba[..., :3]), surface.colour(drawing), inner)

    facing_on_screen = _facing_on_screen(surface, drawing, eye)

    # Each texel, as the camera sees it: grid coordinates for `grid_sample` (y downwards).
    clip = to_clip(texels.positions, matrix)
    ndc = clip[:, :3] / clip[:, 3:4]
    grid = torch.stack([ndc[:, 0], -ndc[:, 1]], dim=1).reshape(1, 1, -1, 2)

    def sample(image: Any, mode: str = "bilinear", at: Any = grid) -> Any:  # [S, S, C] -> [N, C]
        read = F.grid_sample(
            image.permute(2, 0, 1).unsqueeze(0), at, mode=mode, align_corners=False
        )
        return read[0, :, 0].T

    colour_grid = grid
    try:
        field = _alignment(surface, settings, rgba, size)
        colour_grid = grid + sample(field).reshape(1, 1, -1, 2)
    except Exception:  # the alignment is a bonus: without it, the plain projection
        log.warning("the local alignment failed", exc_info=True)
    colours = sample(rgba[..., :3], at=colour_grid)
    nearest_depth = sample(depth.unsqueeze(-1), "nearest")[:, 0]
    confident = sample(confidence.unsqueeze(-1))[:, 0]
    inside = (ndc[:, :2].abs() < 1).all(dim=1).float()
    # The tolerance in normalised device depth at each texel's own distance (`w` in clip space).
    visible = (ndc[:, 2] <= nearest_depth + _device_depth(DEPTH_TOLERANCE, clip[:, 3])).float()
    towards_eye = F.normalize(eye.unsqueeze(0) - texels.positions, dim=1)
    facing = (F.normalize(texels.normals, dim=1) * towards_eye).sum(dim=1)
    ramp = sample(facing_on_screen.unsqueeze(-1))[:, 0]
    smooth_ramp = ramp * ramp * (3 - 2 * ramp)  # smoothstep
    # The facing on the screen decides; the texel's own normal only guards against a surface
    # that turns its back to the camera.
    not_turned_away = (facing > BACK_FACING).float()
    weights = smooth_ramp * not_turned_away * visible * inside * confident * STRENGTH
    if lost_on_screen is not None:
        lost_there = sample(lost_on_screen.unsqueeze(-1))[:, 0]
        clash = material_clash(colours, texels.colours, facing, lost_there)
        weights = weights * (1 - AGREEMENT * clash).clamp(0, 1)
    return colours, weights.clamp(0, 1)


def material_clash(colours: Any, volume: Any, facing: Any, lost_on_screen: Any) -> Any:
    """0..1 per texel: how far the picture lacks the volume's hue where it would be copied.

    On a texel at a grazing angle a few pixels of the picture cover a wide band of the model, so
    the hue is judged texel by texel there; on a facing texel only where the loss covers a real
    patch of the screen (an eye or a mouth, small and surrounded by skin, does not count).
    """
    picture_hue = colours - colours.mean(dim=1, keepdim=True)
    volume_hue = volume - volume.mean(dim=1, keepdim=True)
    chroma = volume_hue.norm(dim=1)
    kept = (picture_hue * volume_hue).sum(dim=1) / (chroma * chroma).clamp(min=1e-5)
    low, ramp = AGREE_TEXEL_CHROMA
    lost = ((AGREE_CUT - kept) / AGREE_CUT).clamp(0, 1) * ((chroma - low) / ramp).clamp(0, 1)
    oblique = ((FACING[1] - facing) / (FACING[1] - FACING[0])).clamp(0, 1)
    return (lost * oblique).maximum(lost_on_screen)


def _hue_lost_on_screen(picture: Any, model: Any, inner: Any) -> Any:
    """On the screen, at the scale of a strand of hair: the share of the volume's hue that the
    picture does not have. `picture` and `model` are [S, S, 3], `inner` [S, S]."""

    def hue(image: Any) -> Any:
        centred = (image - image.mean(dim=-1, keepdim=True)) * inner.unsqueeze(-1)
        centred = centred.permute(2, 0, 1).unsqueeze(0)
        for _ in range(2):
            centred = _box_batch(centred, HUE_BOX)
        return centred[0].permute(1, 2, 0)

    picture_hue, model_hue = hue(picture), hue(model)
    chroma = model_hue.norm(dim=-1)
    kept = (picture_hue * model_hue).sum(dim=-1) / (chroma * chroma).clamp(min=1e-5)
    low, ramp = AGREE_SCREEN_CHROMA
    return ((AGREE_CUT - kept) / AGREE_CUT).clamp(0, 1) * ((chroma - low) / ramp).clamp(0, 1)


def _facing_on_screen(surface: Surface, drawing: Any, eye: Any) -> Any:
    """0..1 per pixel: how squarely the surface faces the camera, creases closed over."""
    import torch
    import torch.nn.functional as F

    vertices, faces = surface.vertices, surface.faces
    by_face = torch.linalg.cross(
        vertices[faces[:, 1]] - vertices[faces[:, 0]], vertices[faces[:, 2]] - vertices[faces[:, 0]]
    )
    by_vertex = torch.zeros_like(vertices).index_add_(
        0, faces.reshape(-1), by_face.repeat_interleave(3, dim=0)
    )
    normal = F.normalize(drawing.interpolate(F.normalize(by_vertex, dim=1)), dim=-1)
    point = drawing.interpolate(vertices)
    facing = (normal * F.normalize(eye - point, dim=-1)).sum(dim=-1).abs() * drawing.covered
    facing = ((facing - FACING[0]) / (FACING[1] - FACING[0])).clamp(0, 1)
    closed = -_grow(-_grow(facing, CLOSE_RADIUS), CLOSE_RADIUS)
    return _box(closed, FACING_BOX)


def _alignment(surface: Surface, settings: Any, rgba: Any, size: int) -> Any:
    """The shift (in grid units, [S, S, 2]) that brings the picture onto the model's features."""
    import torch
    import torch.nn.functional as F

    side = size // ALIGN_SHARE
    drawing = surface.draw(settings, side)
    own = surface.colour(drawing)
    picture = F.interpolate(rgba.permute(2, 0, 1).unsqueeze(0), (side, side), mode="area")
    picture = picture[0].permute(1, 2, 0)
    field = local_align(
        picture[..., :3].cpu().numpy(),
        picture[..., 3].cpu().numpy(),
        own.cpu().numpy(),
        drawing.covered.float().cpu().numpy(),
    )
    return torch.from_numpy(field).to(rgba.device) * (2.0 / side)  # pixels to grid units


def match_palette(
    base: Any,
    target: Any,
    sure: Any,
    families: int = PALETTE_FAMILIES,
    strength: float = PALETTE_STRENGTH,
    limit: float = PALETTE_LIMIT,
    seed: int = 0,
) -> Any:
    """Bring the colours `base` ([N, 3]) towards `target`, family of colours by family.

    The families (k-means on `base`) and the mean shift of each are learnt where `sure` holds,
    then every colour is shifted by the families it is close to. Too few sure texels: no change.
    The random draws are seeded, so that one export gives the same file twice.
    """
    import torch

    chosen = torch.nonzero(sure)[:, 0]
    if len(chosen) < PALETTE_MIN_TEXELS:
        return base
    generator = torch.Generator().manual_seed(seed)

    def shuffled(count: int) -> Any:
        return torch.randperm(count, generator=generator).to(base.device)

    chosen = chosen[shuffled(len(chosen))[:PALETTE_SAMPLE]]
    x, y = base[chosen], target[chosen]
    centres = x[shuffled(len(x))[:families]].clone()
    for _ in range(PALETTE_ROUNDS):
        family = torch.cdist(x, centres).argmin(dim=1)
        for index in range(families):
            if (family == index).any():
                centres[index] = x[family == index].mean(dim=0)
    family = torch.cdist(x, centres).argmin(dim=1)
    no_shift = torch.zeros(3, device=base.device, dtype=base.dtype)
    shifts = torch.stack(
        [
            (y[family == index] - x[family == index]).mean(dim=0)
            if (family == index).sum() > PALETTE_MIN_MEMBERS
            else no_shift
            for index in range(families)
        ]
    ).clamp(-limit, limit)
    out = base.clone()
    for begin in range(0, base.shape[0], PALETTE_CHUNK):
        chunk = base[begin : begin + PALETTE_CHUNK]
        closeness = torch.softmax(-(torch.cdist(chunk, centres) ** 2) / PALETTE_TEMPERATURE, dim=1)
        out[begin : begin + PALETTE_CHUNK] = (chunk + strength * (closeness @ shifts)).clamp(0, 1)
    return out


def _device_depth(length: Any, distance: Any) -> Any:
    """A length along the line of sight, at `distance` from the eye, in normalised device depth.

    The normalised depth is (FAR + NEAR) / (FAR - NEAR) - 2 FAR NEAR / ((FAR - NEAR) distance):
    a small step `length` moves it by its derivative times `length`.
    """
    return length * 2 * FAR * NEAR / ((FAR - NEAR) * distance * distance)


def _extent(surface: Surface) -> float:
    """The largest side of the bounding box of the triangles drawn (the vertices of the whole
    model may be given while only the head's triangles are drawn)."""
    import torch

    points = surface.vertices[torch.unique(surface.faces)]
    return float((points.max(dim=0).values - points.min(dim=0).values).max())


def _grow(image: Any, radius: int) -> Any:
    """Morphological dilation of an [S, S] image by a square of side 2 * radius + 1."""
    import torch.nn.functional as F

    return F.max_pool2d(image[None, None], 2 * radius + 1, 1, radius)[0, 0]


def _box(image: Any, side: int) -> Any:
    """Mean over a square of `side` pixels (odd) around each pixel of an [S, S] image."""
    return _box_batch(image[None, None], side)[0, 0]


def _box_batch(images: Any, side: int) -> Any:
    import torch.nn.functional as F

    # The padding counts as zeros in the mean, as in the prototype.
    return F.avg_pool2d(images, side, 1, side // 2)
