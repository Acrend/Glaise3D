"""Fitting the pieces on a 3D model of the whole character made in one block.

The fit on the picture finds each piece by its colours. On a character of one tint (golden skin,
dress and hair) the pieces can no longer be told apart: the head came out 14 % too small, beside
the body. When the picture has a one-block model, it serves as a 3D template, without looking at
colours: the silhouette of the body under the shoulders, the relief of the face (a front depth
map, high-passed: nose, eye sockets, mouth), the skull of the hair mannequin on the placed skull.

The picture is seen from the front: it places the head in width and height, not in depth. When
the full fit is not trusted, the one-block model can still give the head's depth relative to the
shoulders (`head_depth_from_block`).

Ported from the prototype (`services/web/pieces.py`: `_cale_corps`, `recale_bloc`,
`profondeur_bloc`, and the constants `BLOC_COIFFE`, `BLOC_CORPS`, `BLOC_VISAGE`). Thresholds
come from the prototype's bench of 4 December 2026 (`bench/pieces_bloc.py`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .depth_maps import box_sum, close_holes, fit_silhouette, relief, resize, splat
from .meshes import load_piece, rotate_yaw, sample_surface
from .neck import neck_landmarks

# Points sampled on each surface (fixed seed).
BLOCK_POINTS = 3_000_000
PIECE_POINTS = 1_500_000
# Below these, a measure is not used: the body's front overlap, the agreement of the face's
# relief, and the overlap of head and hair with the top of the block.
BODY_MIN = 0.75
FACE_MIN = 0.50
HAIR_MIN = 0.55
# The head of the proportions of the prototype's mannequin: 0.285 m for a headless body of 1.35 m.
HEAD_SHARE = 0.285 / 1.35


@dataclass
class HairPiece:
    path: Path
    key: str | None = None
    cutout: Path | None = None


def fit_body(
    block: np.ndarray, body: np.ndarray, sizes: tuple[float, float] = (0.66, 1.0)
) -> tuple[float, np.ndarray, dict[str, float]]:
    """Fit a body (points) on the one-block model (points) by their silhouettes, from the front
    then in profile, compared under the line of the shoulders only (70 % of the block's height):
    the long hair of the block covers the top of the bust, and the block's head must say nothing
    of a headless body.

    Two passes from the front: every size at 400 pixels (52 sizes between `sizes`, the body's
    height over the block's), then +-1.5 % by steps of 0.25 % at 800 pixels. The depth comes
    from the profile at the size found. Returns (scale, translation, measures):
    block = scale * body + translation.
    """
    low_b, high_b = block.min(0), block.max(0)
    height_b = float(high_b[1] - low_b[1])
    low_c, high_c = body.min(0), body.max(0)
    margin = 0.05 * height_b
    x0, y1 = low_b[0] - margin, high_b[1] + margin
    s = None
    for resolution in (400, 800):
        k = resolution / height_b
        width = int((high_b[0] - low_b[0] + 2 * margin) * k) + 1
        height = int((height_b + 2 * margin) * k) + 1
        target = splat(block[:, 0], block[:, 1], block[:, 2], k, x0, y1, width, height)
        target = np.isfinite(target).astype(np.float64)
        zone = np.zeros((height, width))
        zone[int((y1 - (low_b[1] + 0.70 * height_b)) * k) :] = 1
        k_c = resolution / float(high_c[1] - low_c[1])
        width_c = int((high_c[0] - low_c[0]) * k_c) + 1
        template = splat(
            body[:, 0], body[:, 1], body[:, 2], k_c, low_c[0], high_c[1], width_c, resolution + 1
        )
        template = np.isfinite(template).astype(np.float64)
        if s is None:
            scales = np.geomspace(sizes[0], sizes[1], 52)
        else:
            scales = s * np.linspace(0.985, 1.015, 13)
        iou, s, x, y = fit_silhouette(template, target, zone, scales)
    scale = s * k_c / k
    tx, ty = x0 + x / k - scale * low_c[0], y1 - y / k - scale * high_c[1]
    # Depth: the same seen in profile, at the size found.
    z0 = low_b[2] - margin
    width_z = int((high_b[2] - low_b[2] + 2 * margin) * k) + 1
    side_b = splat(block[:, 2], block[:, 1], block[:, 0], k, z0, y1, width_z, height)
    side_b = np.isfinite(side_b).astype(np.float64)
    placed = body * scale + np.array([tx, ty, 0.0])
    low_p = placed.min(0)
    side_c = splat(
        placed[:, 2],
        placed[:, 1],
        placed[:, 0],
        k,
        low_p[2],
        placed[:, 1].max(),
        int(np.ptp(placed[:, 2]) * k) + 1,
        int(np.ptp(placed[:, 1]) * k) + 1,
    )
    side_c = np.isfinite(side_c).astype(np.float64)
    iou_z, _, xz, _ = fit_silhouette(side_c, side_b, zone[:, :1] * np.ones((1, width_z)), [1.0])
    tz = z0 + xz / k - low_p[2]
    measures = {"front_iou": round(iou, 3), "side_iou": round(iou_z, 3)}
    return float(scale), np.array([tx, ty, tz]), measures


class _FaceRelief:
    """The relief of the top of the block (above 66 % of its height, 1400 pixels per block
    height) and of the head (501 rows), and the search of the head's nose area in the block."""

    def __init__(self, block: np.ndarray, head: np.ndarray) -> None:
        low_b, high_b = block.min(0), block.max(0)
        self.block_height = height_b = float(high_b[1] - low_b[1])
        self.k_block = 1400.0 / height_b
        self.radius = max(6, round(0.018 * height_b * self.k_block))
        top = block[block[:, 1] > low_b[1] + 0.66 * height_b]
        self.top_low, self.top_high = top.min(0), top.max(0)
        lt, ht = self.top_low, self.top_high
        self.width_t = int((ht[0] - lt[0]) * self.k_block) + 1
        self.height_t = int((ht[1] - lt[1]) * self.k_block) + 1
        self.depth_block = close_holes(
            splat(
                top[:, 0],
                top[:, 1],
                top[:, 2],
                self.k_block,
                lt[0],
                ht[1],
                self.width_t,
                self.height_t,
            ),
            2,
        )
        # Bounded relief: a strand or the edge of a silhouette must weigh no more than a nose.
        self.limit = 0.008 * height_b
        relief_block, _ = relief(self.depth_block, self.radius)
        relief_block = np.clip(relief_block, -self.limit, self.limit)
        self.shape = relief_block.shape
        self.spectrum = np.fft.rfft2(relief_block)
        self.spectrum_squared = np.fft.rfft2(relief_block * relief_block)
        self.head_low, self.head_high = head.min(0), head.max(0)
        head_height = float(self.head_high[1] - self.head_low[1])
        self.k_head = 500.0 / head_height
        self.width_h = int((self.head_high[0] - self.head_low[0]) * self.k_head) + 1
        depth_head = splat(
            head[:, 0],
            head[:, 1],
            head[:, 2],
            self.k_head,
            self.head_low[0],
            self.head_high[1],
            self.width_h,
            501,
        )
        depth_head = close_holes(depth_head, 2)
        self.head_known = np.isfinite(depth_head)
        back = float(np.nanmin(depth_head))
        self.depth_head = np.where(self.head_known, depth_head, back)
        # The tip of the nose: the point furthest forward in the middle of the head (rows 30 to
        # 75 %, the central 24 % of the width), on the depth smoothed over 13 pixels.
        smooth = box_sum(self.depth_head, 6) / box_sum(np.ones_like(self.depth_head), 6)
        cx = self.width_h // 2
        x_from = cx - int(0.12 * self.width_h)
        window = smooth[int(0.30 * 501) : int(0.75 * 501), x_from : cx + int(0.12 * self.width_h)]
        ny, nx = np.unravel_index(int(np.argmax(window)), window.shape)
        self.nose_y, self.nose_x = ny + int(0.30 * 501), nx + x_from
        self.window = (
            self.nose_y - int(0.17 * 501),
            self.nose_y + int(0.12 * 501),
            self.nose_x - int(0.13 * 501),
            self.nose_x + int(0.13 * 501),
        )
        self.floor = (0.0012 * height_b) ** 2
        # The face is on the body's axis, within 6 % of the height: nowhere else is searched.
        middle = block[
            (block[:, 1] > low_b[1] + 0.45 * height_b) & (block[:, 1] < low_b[1] + 0.65 * height_b)
        ]
        self.axis = float(np.median(middle[:, 0]))

    def search(self, sizes: Any, best: tuple | None = None) -> tuple | None:
        """The size and place where the relief of the head's nose area agrees best with the
        block's (normalised cross-correlation), among `sizes` (scales of the head)."""
        top_h, bottom_h, left_h, right_h = self.window
        for s in sizes:
            f = s * self.k_block / self.k_head
            w, h = max(8, round(self.width_h * f)), max(8, round(501 * f))
            depth = s * resize(self.depth_head, w, h)
            known = resize(self.head_known.astype(np.float64), w, h) > 0.5
            relief_head, _ = relief(np.where(known, depth, np.nan), self.radius)
            a, b, c, d = (
                round(top_h * f),
                round(bottom_h * f),
                round(left_h * f),
                round(right_h * f),
            )
            t = np.clip(relief_head[a:b, c:d], -self.limit, self.limit)
            if (
                t.shape[0] < 12
                or t.shape[1] < 12
                or t.shape[0] >= self.height_t
                or t.shape[1] >= self.width_t
            ):
                continue
            t = t - t.mean()
            n = t.size
            spectrum = np.conj(np.fft.rfft2(t, s=self.shape))
            ones = np.conj(np.fft.rfft2(np.ones_like(t), s=self.shape))
            numerator = np.fft.irfft2(self.spectrum * spectrum, s=self.shape)
            s1 = np.fft.irfft2(self.spectrum * ones, s=self.shape)
            s2 = np.fft.irfft2(self.spectrum_squared * ones, s=self.shape)
            energy = max(float((t * t).sum()), n * self.floor)
            ncc = numerator / np.sqrt(np.maximum(s2 - s1 * s1 / n, n * self.floor) * energy)
            ncc = ncc[: self.height_t - t.shape[0] + 1, : self.width_t - t.shape[1] + 1].copy()
            centres = self.top_low[0] + (np.arange(ncc.shape[1]) + t.shape[1] / 2) / self.k_block
            ncc[:, np.abs(centres - self.axis) > 0.06 * self.block_height] = -1
            y, x = np.unravel_index(int(np.argmax(ncc)), ncc.shape)
            if best is None or ncc[y, x] > best[0]:
                best = (float(ncc[y, x]), float(s), int(x), int(y), a, c, t.shape, depth[a:b, c:d])
        return best


def fit_to_block(
    block_path: Path,
    body_path: Path,
    head_path: Path,
    hair: HairPiece | None = None,
    yaws: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> tuple[dict[str, tuple[float, np.ndarray]], dict[str, Any]]:
    """Fit the body, the head and the hair on the one-block model.

    `yaws` are the turns already given to the body, the head and the hair. Returns, per role
    (`body`, `head`, `hair`), (scale, translation) in the block's frame, and the measures.
    """
    block = sample_surface(block_path, BLOCK_POINTS)
    body = sample_surface(body_path, PIECE_POINTS, yaws[0])
    head = sample_surface(head_path, PIECE_POINTS, yaws[1])
    low_b, high_b = block.min(0), block.max(0)
    height_b = float(high_b[1] - low_b[1])
    placed: dict[str, tuple[float, np.ndarray]] = {}
    info: dict[str, Any] = {}
    scale_c, shift_c, info["body"] = fit_body(block, body)
    placed["body"] = (scale_c, shift_c)

    # The head: the relief of its face, from the front.
    face = _FaceRelief(block, head)
    head_height = float(face.head_high[1] - face.head_low[1])
    prior = HEAD_SHARE * float(np.ptp(body[:, 1])) * scale_c / head_height

    hair_geometry = None
    wig = 0.0  # what the hair adds above the skull, in units of the head
    if hair:
        hair_geometry = load_piece(hair.path, hair.key, hair.cutout)
        if yaws[2] and hair_geometry.mannequin is not None:
            hair_geometry.mannequin = rotate_yaw(hair_geometry.mannequin, yaws[2])
            hair_geometry.vertices = rotate_yaw(hair_geometry.vertices, yaws[2])
    # The skull of the removed mannequin must come on the real one (the same landmarks on both
    # sides: top to neck).
    head_marks = neck_landmarks(head)
    ratio, dummy_marks = None, None  # the hair's scale over the head's
    dummy = hair_geometry.mannequin if hair_geometry else None
    if dummy is not None and len(dummy) > 500:
        dummy_marks = neck_landmarks(dummy)
        # Start from the ratio of the heights top to neck. (The mannequin's width is worth
        # nothing: the strands cover its sides and only its middle band is found.)
        ratio = head_marks.height / max(dummy_marks.height, 1e-6)
        if not 0.7 < ratio < 2.2:  # the mannequin was not found (helmet, hood: hardly any key)
            ratio, dummy_marks = None, None
        else:
            wig = ratio * max(float(hair_geometry.vertices[:, 1].max() - dummy[:, 1].max()), 0.0)

    def measure(best: tuple) -> tuple[np.ndarray, np.ndarray, float]:
        """From the best agreement of relief: the nose in the block and in the head, and the
        size read from the nose to the top."""
        _, s_relief, x, y, a, c, _, _ = best
        f = s_relief * face.k_block / face.k_head
        nose_block = np.array(
            [
                face.top_low[0] + (x + face.nose_x * f - c) / face.k_block,
                face.top_high[1] - (y + face.nose_y * f - a) / face.k_block,
            ]
        )
        nose_head = np.array(
            [
                face.head_low[0] + face.nose_x / face.k_head,
                face.head_high[1] - face.nose_y / face.k_head,
            ]
        )
        column = block[np.abs(block[:, 0] - nose_block[0]) < 0.05 * height_b]
        gap = 0.004 * height_b if ratio else 0.0
        above_nose = float(column[:, 1].max()) - float(nose_block[1]) - gap
        size = above_nose / max(float(face.head_high[1] - nose_head[1]) + wig, 1e-6)
        return nose_block, nose_head, float(size)

    # Two measures of the size, which must agree:
    #   relief  the spacing of eyes, nose and mouth (60 pixels in the block: precise for the
    #           place, fragile for the size, and wrong when the "nose" of the piece is the brim
    #           of a hat or a strand);
    #   top     the head, hair included, fits between the nose found and the top of the block
    #           (a long length).
    best = face.search(np.geomspace(0.75, 1.35, 49) * prior)
    best = face.search(best[1] * np.linspace(0.975, 1.025, 13), best)  # second pass, 0.4 % steps
    nose_block, nose_head, size_top = measure(best)
    agree = 0.88 < size_top / best[1] < 1.12
    if not agree:
        # The relief may have caught the wrong size. Search it again around the size from the
        # top; if it is found clearly there and the top, read again from there, still says the
        # same size, the two agree.
        again = face.search(size_top * np.linspace(0.92, 1.08, 17))
        if again is not None and again[0] >= FACE_MIN:
            nose_again, head_again, top_again = measure(again)
            if 0.9 < top_again / again[1] < 1.1:
                best, nose_block, nose_head = again, nose_again, head_again
                size_top, agree = top_again, True
    score, size_relief, x, y, _, _, window_shape, depth_window = best
    scale_h = float(size_top) if agree else float(size_relief)
    shift_h = np.array(
        [nose_block[0] - scale_h * nose_head[0], nose_block[1] - scale_h * nose_head[1], 0.0]
    )
    under = face.depth_block[y : y + window_shape[0], x : x + window_shape[1]]
    known = np.isfinite(under)
    shift_h[2] = (
        float(np.median((under - depth_window * (scale_h / size_relief))[known]))
        if known.any()
        else 0.0
    )
    placed["head"] = (scale_h, shift_h)
    info["head"] = {
        "relief_agreement": round(score, 3),
        "size_against_proportion": round(scale_h / prior, 3),
        "size_relief": round(size_relief, 4),
        "size_top": round(size_top, 4),
        "sizes_agree": bool(agree),
    }

    # The hair: the skull of the removed mannequin comes on the skull of the placed head.
    if hair and ratio:
        fitted = _fit_hair(
            block, head, hair_geometry, head_marks, dummy_marks, ratio, scale_h, shift_h, nose_block
        )
        if fitted["iou"] >= HAIR_MIN:  # otherwise the hair follows the head, as placed before
            placed["hair"] = (fitted["scale"], fitted["shift"])
        info["hair"] = {
            "mannequin_points": len(dummy),
            "hair_on_head": round(fitted["ratio"], 3),
            "top_iou": round(fitted["iou"], 3),
        }
    elif hair:
        info["hair"] = {"mannequin_points": 0 if dummy is None else len(dummy)}
    return placed, info


def _fit_hair(
    block: np.ndarray,
    head: np.ndarray,
    hair: Any,
    head_marks: Any,
    dummy_marks: Any,
    ratio: float,
    scale_h: float,
    shift_h: np.ndarray,
    nose_block: np.ndarray,
) -> dict[str, Any]:
    """Skulls on top of each other: the same top (the hair 0.4 % of the block higher), the same
    axis, the same middle front to back. The hair's size is the one where head and hair together
    cover the top of the block best (above the chin), searched from -24 % to +30 % of the ratio
    of the heights."""
    low_b, high_b = block.min(0), block.max(0)
    height_b = float(high_b[1] - low_b[1])
    dummy = hair.mannequin

    def upper(points: np.ndarray, height: float) -> np.ndarray:
        return points[points[:, 1] > points[:, 1].max() - 0.45 * height]

    def centre(points: np.ndarray) -> np.ndarray:
        return np.array(
            [
                (np.percentile(points[:, 0], 1) + np.percentile(points[:, 0], 99)) / 2,
                points[:, 1].max(),
                (np.percentile(points[:, 2], 1) + np.percentile(points[:, 2], 99)) / 2,
            ]
        )

    head_top = centre(upper(head, head_marks.height))
    dummy_top = centre(upper(dummy, dummy_marks.height))

    def pose(q: float) -> tuple[float, np.ndarray]:
        lift = np.array([0, 0.004 * height_b, 0])
        return q * scale_h, scale_h * head_top + shift_h + lift - q * scale_h * dummy_top

    k = 700.0 / height_b
    bottom = float(nose_block[1]) - 0.06 * height_b
    x0, y1 = low_b[0], high_b[1] + 0.03 * height_b
    width, height = int((high_b[0] - low_b[0]) * k) + 1, int((y1 - bottom) * k) + 1

    def mask(points: np.ndarray) -> np.ndarray:
        depth = splat(points[:, 0], points[:, 1], points[:, 2], k, x0, y1, width, height)
        return np.isfinite(close_holes(depth, 2))

    block_mask = mask(block[block[:, 1] > bottom])
    head_mask = mask((head * scale_h + shift_h)[::4])
    tries = []
    for q in ratio * np.linspace(0.76, 1.30, 28):
        s, t = pose(q)
        both = head_mask | mask(hair.vertices * s + t)
        overlap = float((both & block_mask).sum()) / max(float((both | block_mask).sum()), 1.0)
        tries.append((overlap, float(q)))
    iou, ratio = max(tries)
    scale, shift = pose(ratio)
    return {"iou": iou, "ratio": ratio, "scale": float(scale), "shift": shift}


def head_depth_from_block(
    head: np.ndarray, body: np.ndarray, block: np.ndarray
) -> dict[str, float] | None:
    """How far to move the head forward (Z, metres of the assembly) so that it sits, relative to
    the shoulders, where it is on the one-block model. None when the block does not look enough
    like the assembly.

    Measured with boxes (4th to 96th percentiles), without a 3D fit: on the prototype's bench of
    4 December it went the same way as ICP on five characters out of six, by the same amounts.
    The block is brought to the assembly's height; the head band is above 35 % of the head (skull
    and face, no neck), the block's within 0.65 head widths of it (not a staff or a raised hand
    beside it); the shoulders are the top 12 % of the body's height, within 0.12 of its axis. The
    block's head must be 0.8 to 1.3 times as wide and 0.7 to 1.5 times as deep as the piece, and
    the shift at most 10 % of the height.
    """

    def middle(points: np.ndarray, axis: int) -> float:
        return (np.percentile(points[:, axis], 4) + np.percentile(points[:, axis], 96)) / 2

    def extent(points: np.ndarray, axis: int) -> float:
        return np.percentile(points[:, axis], 96) - np.percentile(points[:, axis], 4)

    if min(len(head), len(body), len(block)) < 500:
        return None
    y0 = min(body[:, 1].min(), head[:, 1].min())
    height_a, height_b = head[:, 1].max() - y0, block[:, 1].max() - block[:, 1].min()
    origin_b = np.array([middle(block, 0), block[:, 1].min(), 0.0])
    scaled = (block - origin_b) * (height_a / height_b) + np.array([middle(body, 0), y0, 0.0])
    cut = head[:, 1].min() + 0.35 * (head[:, 1].max() - head[:, 1].min())
    head_band = head[head[:, 1] > cut]
    cx, wx = middle(head_band, 0), extent(head_band, 0)
    block_head = scaled[(scaled[:, 1] > cut) & (np.abs(scaled[:, 0] - cx) < 0.65 * wx)]
    shoulders_y = body[:, 1].max()
    shoulders = body[body[:, 1] > shoulders_y - 0.12 * height_a]
    block_shoulders = scaled[
        (scaled[:, 1] < shoulders_y) & (scaled[:, 1] > shoulders_y - 0.12 * height_a)
    ]
    shoulders = shoulders[np.abs(shoulders[:, 0] - middle(shoulders, 0)) < 0.12 * height_a]
    block_shoulders = block_shoulders[
        np.abs(block_shoulders[:, 0] - middle(block_shoulders, 0)) < 0.12 * height_a
    ]
    if min(len(block_head), len(head_band), len(shoulders), len(block_shoulders)) < 100:
        return None
    wide = extent(block_head, 0) / max(wx, 1e-6)
    deep = extent(block_head, 2) / max(extent(head_band, 2), 1e-6)
    dz = (middle(block_head, 2) - middle(block_shoulders, 2)) - (
        middle(head_band, 2) - middle(shoulders, 2)
    )
    # A block in profile, another headdress: abstain.
    if not (0.8 < wide < 1.3 and 0.7 < deep < 1.5) or abs(dz) > 0.1 * height_a:
        return None
    return {
        "dz": float(dz),
        "share": float(dz / height_a),
        "wide": float(wide),
        "deep": float(deep),
    }
