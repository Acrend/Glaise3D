"""Finding the camera that took the source picture, so that the picture can be laid on the model.

TRELLIS.2 builds the model from one picture, but does not say from where that picture looks at
it. The camera is found again by comparison: the model is drawn from a trial camera, and its
silhouette and colours are compared with the cut-out picture. The camera that makes them agree
best wins (`fit_camera`).

The rasteriser of this worker (`rasterise.py`) draws triangles and nothing else: it gives no
gradient of the silhouette with respect to the camera. So the search is the prototype's
gradient-free one (`compass`): try each setting a little up and a little down, keep what lowers
the loss, halve the step when nothing does.

Conventions, those of the prototype:

- "Display axes": Y up, the front of the model towards +Z, which are also glTF's. TRELLIS.2's
  (x, y, z) becomes (x, z, -y), and the model is centred and scaled to a largest side of 1.
- A camera is six numbers: azimuth and elevation (radians; azimuth 0 looks at the front, and
  turning it positive moves the camera towards the model's +X side), the log of its distance,
  the log of a zoom applied after the perspective, and a shift of the picture (x, y, in
  normalised device coordinates). The field of view is fixed at 30 degrees.
- Pictures are tensors [H, W, C] in 0..1 with row 0 at the top, as Pillow gives them.

Everything here is PyTorch, on the device of the tensors given: the GPU in the worker, the CPU
in the unit tests.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .rasterise import rasterise_view

log = logging.getLogger(__name__)

FIELD_OF_VIEW = 30.0  # degrees, square pictures
NEAR, FAR = 0.1, 20.0
# The camera starts this far from a model of size 1, and stays there: a silhouette barely fixes
# the distance, and in the prototype letting it drift changed the perspective of faces (features
# moved by 22 pixels instead of 14).
START_DISTANCE = 4.0
# Where the search starts, (azimuth, elevation) in radians: from the front (a character), then
# three-quarter views (an object). The best fit of all starts is kept.
STARTS = ((0.0, 0.1), (0.6, 0.3), (-0.6, 0.3), (0.0, 0.45))
# A start whose silhouettes overlap this well ends the search: the others would not do better.
GOOD_ENOUGH_IOU = 0.93
# Side of the pictures compared during the search, in pixels.
FIT_SIZE = 512
# The loss is the silhouette error plus this share of the colour error, which tells the front
# of a model from its back where the two outlines are alike.
COLOUR_WEIGHT = 0.15
# Above this many triangles the search runs on a simplified copy: at 512 pixels the triangles of
# a dense mesh are smaller than a pixel. The prototype's fit drifted on 3 dense exports of 3
# (overlap 0.0) and held at 0.92 on the same model at 60,000 triangles.
PROXY_ABOVE, PROXY_FACES = 30_000, 20_000

# The gradient-free search. One step per camera setting, in the order of `camera_matrix`: azimuth,
# elevation, log distance (never searched, see START_DISTANCE), log zoom, shift x, shift y.
COMPASS_STEPS = (0.10, 0.08, 0.0, 0.04, 0.02, 0.02)
COMPASS_STOPS = (0.002, 0.002, 1.0, 0.0008, 0.0004, 0.0004)
COMPASS_SEARCHED = (0, 1, 3, 4, 5)
COMPASS_ROUNDS = 40
# A setting moves at most this many steps in one direction per round.
COMPASS_STRIDES = 8
# Radians: beyond this the camera looks almost straight down or up, where azimuth means nothing.
MAX_ELEVATION = 1.4

# (positions, triangles, target triangle count) -> (positions, triangles) of a simplified copy
Simplify = Callable[[Any, Any, int], tuple[Any, Any]]


def to_display(points: Any) -> Any:
    """TRELLIS.2's axes (Z up, front towards -Y) to display axes: (x, y, z) becomes (x, z, -y)."""
    import torch

    return torch.stack([points[:, 0], points[:, 2], -points[:, 1]], dim=1)


def framing(points: Any) -> tuple[Any, float]:
    """The centre of the bounding box of `points` and the factor that makes its largest side 1."""
    low, high = points.min(dim=0).values, points.max(dim=0).values
    return (low + high) / 2, 1.0 / float((high - low).max())


def start(azimuth: float, elevation: float, device: Any = None) -> Any:
    """The six settings of a camera at the starting distance, without zoom or shift."""
    import torch

    return torch.tensor(
        [azimuth, elevation, math.log(START_DISTANCE), 0.0, 0.0, 0.0], device=device
    )


def camera_matrix(settings: Any) -> tuple[Any, Any]:
    """The 4 x 4 matrix from display axes to clip space, and the position of the camera's eye.

    The camera looks at the origin with Y up. The zoom and the shift act on the picture after
    the perspective: x' = zoom * x + shift_x (in normalised device coordinates).
    """
    import torch

    azimuth, elevation, log_distance, log_zoom, shift_x, shift_y = settings
    device = settings.device
    eye = torch.exp(log_distance) * torch.stack(
        [
            torch.sin(azimuth) * torch.cos(elevation),
            torch.sin(elevation),
            torch.cos(azimuth) * torch.cos(elevation),
        ]
    )
    forward = -eye / eye.norm()
    right = torch.linalg.cross(forward, torch.tensor([0.0, 1.0, 0.0], device=device))
    right = right / right.norm()
    up = torch.linalg.cross(right, forward)
    turn = torch.stack([right, up, -forward])
    view = torch.eye(4, device=device)
    view = torch.cat([torch.cat([turn, (-turn @ eye)[:, None]], dim=1), view[3:]], dim=0)
    focal = 1.0 / math.tan(math.radians(FIELD_OF_VIEW) / 2)
    perspective = torch.tensor(
        [
            [focal, 0, 0, 0],
            [0, focal, 0, 0],
            [0, 0, (FAR + NEAR) / (NEAR - FAR), 2 * FAR * NEAR / (NEAR - FAR)],
            [0, 0, -1, 0],
        ],
        dtype=torch.float32,
        device=device,
    )
    matrix = perspective @ view
    zoom = torch.exp(log_zoom)
    zero = torch.zeros(4, device=device)
    shift = torch.stack([shift_x * matrix[3], shift_y * matrix[3], zero, zero])
    scaled = torch.stack([zoom * matrix[0], zoom * matrix[1], matrix[2], matrix[3]])
    return scaled + shift, eye


def to_clip(points: Any, matrix: Any) -> Any:
    """[N, 3] points to [N, 4] clip coordinates."""
    import torch

    return torch.cat([points, torch.ones_like(points[:, :1])], dim=1) @ matrix.T


@dataclass
class Drawing:
    """A mesh drawn from a camera, nearest triangle first, `size` pixels square.

    `face` is the triangle seen at each pixel (-1: nothing), `weights` its barycentric weights
    at the pixel's centre, corrected for perspective (so that they interpolate positions and
    texture coordinates exactly), and `depth` the depth in normalised device coordinates
    (-1 near, 1 far; 1 where nothing is drawn).
    """

    face: Any  # [S, S] long
    weights: Any  # [S, S, 3]
    depth: Any  # [S, S]
    faces: Any  # [F, 3] the triangles of the mesh drawn

    @property
    def covered(self) -> Any:
        return self.face >= 0

    def interpolate(self, values: Any) -> Any:
        """A per-vertex attribute ([V, C]) at every pixel: [S, S, C], zeros where nothing is."""
        corners = values[self.faces[self.face.clamp(min=0)]]  # [S, S, 3, C]
        inside = self.covered.unsqueeze(-1).to(values.dtype)
        return (corners * self.weights.unsqueeze(-1)).sum(dim=2) * inside


def draw(clip: Any, faces: Any, size: int) -> Drawing:
    """Draw a mesh given in clip coordinates ([V, 4], all in front of the camera)."""
    import torch

    faces = faces.long()
    w = clip[:, 3]
    ndc = clip[:, :3] / w.unsqueeze(1)
    # Picture coordinates in 0..1: x to the right, y downwards (row 0 at the top).
    xy = torch.stack([(ndc[:, 0] + 1) / 2, (1 - ndc[:, 1]) / 2], dim=1)
    face, screen = rasterise_view(xy, ndc[:, 2], faces, size)
    covered = face >= 0
    corners = faces[face.clamp(min=0)]  # [S, S, 3]
    # The depth in normalised coordinates varies linearly on the screen.
    depth = (screen * ndc[corners, 2]).sum(dim=-1)
    depth = torch.where(covered, depth, torch.ones_like(depth))
    # Attributes vary linearly in space, not on the screen: each weight is divided by the
    # depth of its corner (w), then the three are brought back to a sum of one.
    over_w = screen / w[corners]
    weights = over_w / over_w.sum(dim=-1, keepdim=True).clamp(min=1e-20)
    weights = weights * covered.unsqueeze(-1)
    return Drawing(face=face, weights=weights.float(), depth=depth.float(), faces=faces)


@dataclass
class Surface:
    """A mesh in display axes, centred and of size 1, with its colours.

    The colours are given either per vertex (`colours`, [V, 3]), or as a texture (`uvs` [V, 2]
    and `texture` [H, W, 3], row 0 at v = 0, the layout of the export).
    """

    vertices: Any  # [V, 3]
    faces: Any  # [F, 3]
    colours: Any = None
    uvs: Any = None
    texture: Any = None

    def colour(self, drawing: Drawing) -> Any:
        """The colour at every pixel of a drawing of this surface: [S, S, 3], black where empty."""
        import torch.nn.functional as F

        if self.colours is not None:
            return drawing.interpolate(self.colours)
        uv = drawing.interpolate(self.uvs)
        size = uv.shape[0]
        # Bilinear, the texture's border repeated, as the prototype's rasteriser read it.
        sampled = F.grid_sample(
            self.texture.permute(2, 0, 1).unsqueeze(0),
            (uv * 2 - 1).reshape(1, size, size, 2),
            mode="bilinear",
            padding_mode="border",
            align_corners=False,
        )
        return sampled[0].permute(1, 2, 0) * drawing.covered.unsqueeze(-1)

    def draw(self, settings: Any, size: int) -> Drawing:
        matrix, _ = camera_matrix(settings)
        return draw(to_clip(self.vertices, matrix), self.faces, size)


@dataclass
class Fit:
    settings: Any  # the six numbers of the camera found
    iou: float  # how well the silhouettes of the model and the picture overlap, 0..1


def compass(loss: Callable[[Any], float], first: Any) -> tuple[Any, float, int]:
    """Gradient-free search of the camera settings that minimise `loss`, from `first`.

    Round after round, each searched setting is tried one step up, then one step down; in the
    direction that lowers the loss it keeps moving, up to `COMPASS_STRIDES` steps. When neither
    direction gains, its step is halved. The search ends when every step is below its stop, or
    after `COMPASS_ROUNDS` rounds. Returns the settings, their loss and the number of trials.
    """
    import torch

    settings, best, tries = first.clone(), loss(first), 1
    directions = torch.eye(6, device=first.device)
    steps = list(COMPASS_STEPS)
    for _ in range(COMPASS_ROUNDS):
        for index in COMPASS_SEARCHED:
            for sign in (1.0, -1.0):
                gained = False
                for _stride in range(COMPASS_STRIDES):
                    trial = settings + sign * steps[index] * directions[index]
                    if abs(float(trial[1])) > MAX_ELEVATION:
                        break
                    value = loss(trial)
                    tries += 1
                    if not value < best:
                        break
                    settings, best, gained = trial, value, True
                if gained:
                    break
            else:  # neither direction gained
                steps[index] *= 0.5
        if all(step < stop for step, stop in zip(steps, COMPASS_STOPS, strict=True)):
            break
    return settings, best, tries


def fit_camera(
    surface: Surface,
    picture: Any,
    starts: tuple[tuple[float, float], ...] = STARTS,
    simplify: Simplify | None = None,
    size: int = FIT_SIZE,
) -> Fit:
    """Find the camera from which `surface` looks like `picture` ([H, W, 4] cut-out, square).

    `simplify` makes the lighter copy a dense mesh is fitted on; without it (or if it fails)
    the full mesh is used. The overlap reported is always that of the full mesh.
    """
    import torch
    import torch.nn.functional as F

    with torch.no_grad():
        small = F.interpolate(picture.permute(2, 0, 1).unsqueeze(0), (size, size), mode="area")
        small = small[0].permute(1, 2, 0)
        target_alpha, target_colour = small[..., 3], small[..., :3]
        target_premultiplied = target_colour * target_alpha.unsqueeze(-1)
        proxy = _proxy(surface, simplify) if simplify is not None else None

        def compare(settings: Any, on: Surface) -> tuple[float, float]:
            """(loss, overlap of the silhouettes) for one camera."""
            drawing = on.draw(settings, size)
            alpha = drawing.covered.float()
            colour = on.colour(drawing)
            both = alpha * target_alpha
            silhouette = ((alpha - target_alpha) ** 2).mean()
            colour_error = ((colour - target_premultiplied).abs().mean(dim=-1) * both).sum()
            colour_error = colour_error / both.sum().clamp(min=1)
            union = (alpha + target_alpha - both).sum().clamp(min=1)
            return float(silhouette + COLOUR_WEIGHT * colour_error), float(both.sum() / union)

        searched = proxy or surface
        best: tuple[float, float, Any] | None = None
        for azimuth, elevation in starts:
            if best is not None and best[1] > GOOD_ENOUGH_IOU:
                break
            first = _framed_start(surface, azimuth, elevation, target_alpha, size)
            if first is None:
                continue
            settings, _, tries = compass(lambda trial: compare(trial, searched)[0], first)
            value, iou = compare(settings, searched)
            log.debug(
                "camera fit from %s: %d trials, loss %.4f, iou %.3f", first, tries, value, iou
            )
            if best is None or value < best[0]:
                best = (value, iou, settings.clone())
        if best is None:
            raise ValueError("the model or the picture is empty")
        _, iou, settings = best
        if proxy is not None:
            iou = compare(settings, surface)[1]
    return Fit(settings=settings, iou=iou)


def _framed_start(
    surface: Surface, azimuth: float, elevation: float, target_alpha: Any, size: int
) -> Any:
    """A starting camera whose zoom and shift lay the model's outline over the picture's.

    The cut-out picture is cropped on its subject, so the model should fill it the same way.
    Returns None when the model or the picture shows nothing.
    """
    import torch

    settings = start(azimuth, elevation, surface.vertices.device)
    model_rows, model_columns = torch.nonzero(surface.draw(settings, size).covered, as_tuple=True)
    rows, columns = torch.nonzero(target_alpha > 0.5, as_tuple=True)
    if len(model_columns) == 0 or len(columns) == 0:
        return None
    # Rows counted from the bottom, as the device coordinates count y.
    model_rows, rows = size - 1 - model_rows, size - 1 - rows

    def extent(values: Any) -> float:
        return float(values.max() - values.min())

    def centre(values: Any) -> float:
        return float(values.max() + values.min()) / 2 / size * 2 - 1

    zoom = max(extent(columns), extent(rows)) / max(extent(model_columns), extent(model_rows))
    settings[3] = math.log(zoom)
    settings[4] = centre(columns) - centre(model_columns) * zoom
    settings[5] = centre(rows) - centre(model_rows) * zoom
    return settings


def _proxy(surface: Surface, simplify: Simplify) -> Surface | None:
    """A lighter copy of a dense surface, coloured per vertex from the texture, or None.

    The colours tell the front from the back during the fit; each vertex of the copy takes that
    of the nearest vertex of the full mesh.
    """
    import torch
    import torch.nn.functional as F
    from scipy.spatial import cKDTree

    if surface.faces.shape[0] <= PROXY_ABOVE:
        return None
    try:
        vertices, faces = simplify(surface.vertices, surface.faces, PROXY_FACES)
    except Exception:  # without the copy, the fit runs on the full mesh
        log.warning("no simplified copy for the camera fit", exc_info=True)
        return None
    if surface.colours is not None:
        colours = surface.colours
    else:
        colours = F.grid_sample(
            surface.texture.permute(2, 0, 1).unsqueeze(0),
            (surface.uvs * 2 - 1).reshape(1, 1, -1, 2),
            mode="bilinear",
            align_corners=False,
        )[0, :, 0].T
    nearest = cKDTree(surface.vertices.cpu().numpy()).query(vertices.cpu().numpy(), k=1)[1]
    picked = colours[torch.from_numpy(nearest).to(colours.device)].contiguous()
    return Surface(vertices=vertices.float(), faces=faces.long(), colours=picked)
