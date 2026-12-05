"""Finding each piece in the picture of the whole character, by its colours and its silhouette.

Every pixel of the character is shared among the pieces whose colours it has (histograms of
their views). The silhouette of each piece then slides over its share at every plausible size,
and the best overlap wins: intersection over union, which favours neither small nor large sizes.
The body goes first and its place is taken from the others: the skin of the face is no longer
mistaken for that of the legs.

Ported from the prototype (`services/web/pieces.py`: `_rgba`, `_PART`, `recale`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from .facing import View
from .keycolour import is_key

# Height in pixels the picture and the views are compared at.
SIDE = 288
# Colour histograms have 6 levels per channel.
LEVELS = 6
# Roles that are thin (a garment, a held object): they overlap little even when well placed.
FREE_ROLES = ("object", "garment")
# Share of the character's height a piece may take in the picture: the bounds of the search.
HEIGHT_SHARE = {
    "body": (0.6, 1.0),
    "head": (0.1, 0.4),
    "head_hair": (0.1, 0.5),
    "hair": (0.12, 1.0),
    "torso": (0.2, 0.6),
    "legs": (0.3, 0.75),
    "arm": (0.15, 0.6),
    "hand": (0.04, 0.25),
    "foot": (0.04, 0.25),
}
OTHER_SHARE = (0.04, 1.0)
# Sizes tried per piece, spaced geometrically between the bounds above.
SIZES = 36
# The top of a bald head is under the hair in the picture: only the face is compared.
BALD_SKULL = 0.42
# A fit below this overlap is not believed (1 = same silhouette and colours).
FIT_MIN = 0.4
# The bald-head search by its face: sizes, and the centred correlation it must beat.
FACE_SIZES = 48
FACE_SKULL = 0.45
FACE_MIN = 0.35


@dataclass
class Candidate:
    """A piece to look for: its role, and its view (None: it is not looked for)."""

    role: str
    view: View | None


def cutout_view(path: Path, side: int, key: str | None = None) -> View | None:
    """A cutout brought to `side` pixels high at most and cropped to the subject (alpha above
    40/255); the key colour of a mannequin, when given, is made transparent first."""
    image = Image.open(path).convert("RGBA")
    if key:
        pixels = np.asarray(image).copy()
        pixels[is_key(pixels[..., :3].astype(np.float32) / 255.0, key, wide=True), 3] = 0
        image = Image.fromarray(pixels, "RGBA")
    box = image.getchannel("A").point(lambda a: 255 if a > 40 else 0).getbbox()
    if not box:
        return None
    image = image.crop(box)
    scale = side / image.height
    size = (max(2, round(image.width * scale)), max(2, round(image.height * scale)))
    image = image.resize(size, Image.Resampling.LANCZOS)
    pixels = np.asarray(image, dtype=np.float32) / 255.0
    return pixels[..., :3] * pixels[..., 3:], pixels[..., 3]


def _resized(pixels: np.ndarray, width: int, height: int) -> np.ndarray:
    """An image in 0..1 (one channel or several) resized bilinearly through 8 bits, as the
    prototype did."""
    image = Image.fromarray((pixels * 255).astype(np.uint8))
    resized = image.resize((width, height), Image.Resampling.BILINEAR)
    return np.asarray(resized, dtype=np.float64) / 255


def _unpremultiplied(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    return rgb / np.maximum(alpha, 1e-3)[..., None]


def _centred_correlation(a: np.ndarray, b: np.ndarray) -> float:
    """Correlation of two lists of colours, each centred on its mean."""
    u, v = a - a.mean(0), b - b.mean(0)
    return float((u * v).sum() / max(np.sqrt((u**2).sum() * (v**2).sum()), 1e-6))


class _Search:
    """The picture of the character, and the pieces' colours, shared by every search."""

    def __init__(self, master: View, candidates: list[Candidate], side: int) -> None:
        self.rgb, self.alpha = master
        self.height, self.width = self.alpha.shape
        self.colours = _unpremultiplied(self.rgb, self.alpha)
        self.candidates = candidates
        self.histograms = [self._histogram(c.view) for c in candidates]
        self.bins = self._bins(self.rgb, self.alpha)
        self.pad = side // 3  # a piece may stick out of the frame a little
        self.shape = (self.height + 2 * self.pad, self.width + 2 * self.pad)
        self.found: list[dict[str, Any] | None] = [None] * len(candidates)

    @staticmethod
    def _bins(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
        colour = np.clip(_unpremultiplied(rgb, alpha), 0, 0.999)  # colour without the edge's fade
        q = (colour * LEVELS).astype(np.int32)
        return q[..., 0] * LEVELS * LEVELS + q[..., 1] * LEVELS + q[..., 2]

    def _histogram(self, view: View | None) -> np.ndarray | None:
        if view is None:
            return None
        counts = np.bincount(self._bins(*view)[view[1] > 0.6], minlength=LEVELS**3)
        counts = counts.astype(np.float64)
        return counts / max(counts.sum(), 1.0) + 1e-5

    def find(
        self, i: int, free: np.ndarray, rivals: list[int], below: int | None = None
    ) -> np.ndarray | None:
        """Place piece `i` in the part of the character still free; returns the silhouette laid
        on the picture. `below`: the row under which nothing is looked at, neither in the picture
        nor in the piece."""
        pad, shape, height, width = self.pad, self.shape, self.height, self.width
        total = sum(self.histograms[j][self.bins] for j in rivals)
        likely = np.zeros(shape, dtype=np.float64)
        likely[pad : pad + height, pad : pad + width] = self.histograms[i][self.bins] / total * free
        zone_spectrum = None
        if below is not None:
            likely[pad + below :] = 0
            zone = np.zeros(shape)
            zone[: pad + below] = 1
            zone_spectrum = np.fft.rfft2(zone)
        likely_spectrum, area = np.fft.rfft2(likely), float(likely.sum())
        if area < 8:
            return None
        role = self.candidates[i].role
        low, high = HEIGHT_SHARE.get(role, OTHER_SHARE)
        silhouette, best = self.candidates[i].view[1], None
        for share in np.geomspace(low, high, SIZES):
            h = max(6, round(share * height))
            w = max(4, round(silhouette.shape[1] * h / silhouette.shape[0]))
            if h > shape[0] or w > shape[1]:
                continue
            template = _resized(silhouette, w, h)
            if role == "head":
                template[: int(BALD_SKULL * h)] = 0
            spectrum = np.conj(np.fft.rfft2(template, s=shape))
            window = (slice(0, shape[0] - h + 1), slice(0, shape[1] - w + 1))
            inter = np.fft.irfft2(likely_spectrum * spectrum, s=shape)[window]
            if zone_spectrum is None:
                mine = template.sum()
            else:
                mine = np.fft.irfft2(zone_spectrum * spectrum, s=shape)[window]
            iou = inter / np.maximum(mine + area - inter, 1.0)
            y, x = np.unravel_index(int(np.argmax(iou)), iou.shape)
            if best is None or iou[y, x] > best[0]:
                best = (float(iou[y, x]), x - pad, y - pad, w, h, template)
        if best is None:
            return None
        iou, x, y, w, h, template = best
        self.found[i] = {
            "cx": float((x + w / 2 - width / 2) / height),
            "top": float(y / height),
            "h": h / height,
            "w": w / height,
            "iou": round(iou, 3),
        }
        self._colour_agreement(i, template, x, y, w, h)
        placed = np.zeros(shape)
        placed[y + pad : y + pad + h, x + pad : x + pad + w] = template
        return placed[pad : pad + height, pad : pad + width]

    def _colour_agreement(
        self, i: int, template: np.ndarray, x: int, y: int, w: int, h: int
    ) -> None:
        """How well the colours agree where the piece was laid (centred correlation): it tells
        apart two orientations of the same piece."""
        xa, ya = max(x, 0), max(y, 0)
        xb, yb = min(x + w, self.width), min(y + h, self.height)
        if xb - xa <= 4 or yb - ya <= 4:
            return
        rgb, alpha = self.candidates[i].view
        colours = _resized(np.clip(_unpremultiplied(rgb, alpha), 0, 1), w, h)
        piece = (slice(ya - y, yb - y), slice(xa - x, xb - x))
        picture = (slice(ya, yb), slice(xa, xb))
        both = (template[piece] > 0.5) & (self.alpha[picture] > 0.5)
        if both.sum() > 30:
            agreement = _centred_correlation(self.colours[picture][both], colours[piece][both])
            self.found[i]["agreement"] = round(agreement, 3)

    def find_bald_head(self, head: int, hair: int) -> None:
        """A bald head when the picture has hair: its skull is hidden there, and the overlap does
        not find it. Where it starts is known (under the top of the hair, on its axis): its size
        is the one where its face (eyes, mouth, chin) falls on the picture's."""
        height, width = self.height, self.width
        rgb, alpha = self.candidates[head].view
        x0 = width / 2 + self.found[hair]["cx"] * height
        y0 = self.found[hair]["top"] * height
        rgba = np.concatenate([_unpremultiplied(rgb, alpha), alpha[..., None]], -1)
        best = None
        for share in np.geomspace(0.1, 0.4, FACE_SIZES):
            h = max(8, round(share * height))
            w = max(6, round(alpha.shape[1] * h / alpha.shape[0]))
            template = _resized(np.clip(rgba, 0, 1), w, h)
            face = template[..., 3] > 0.5
            face[: int(FACE_SKULL * h)] = False
            for dy in range(0, max(2, round(0.08 * height))):
                reach = round(0.03 * height)
                for dx in range(-reach, reach + 1):
                    x, y = round(x0 - w / 2) + dx, round(y0) + dy
                    if x < 0 or y < 0 or x + w > width or y + h > height:
                        continue
                    # Centred correlation: a shrunk face laid on flat skin no longer "fits",
                    # the eyes and the mouth must fall on the picture's.
                    picture = self.colours[y : y + h, x : x + w][face]
                    error = -_centred_correlation(picture, template[..., :3][face])
                    if best is None or error < best[0]:
                        best = (error, x, y, w, h)
        if best and best[0] < -FACE_MIN:
            error, x, y, w, h = best
            self.found[head] = {
                "cx": float((x + w / 2 - width / 2) / height),
                "top": float(y / height),
                "h": h / height,
                "w": w / height,
                "iou": 1.0,
                "face": round(error, 4),
            }


def fit_to_master(
    master: Path | None, candidates: list[Candidate], side: int = SIDE
) -> list[dict[str, Any] | None]:
    """Find each piece in the picture of the whole character (a cutout, with its alpha).

    Returns, per piece, `{cx, top, h, w, iou}` in shares of the character's height in the
    picture (`cx` from its axis, `top` from the top), or None. The body also gets `collar`, the
    top of the body on its axis; a piece may get `agreement` (of colours) and a bald head found by
    its face gets `face`.
    """
    picture = cutout_view(master, side) if master else None
    if picture is None:
        return [None] * len(candidates)
    search = _Search(picture, candidates, side)
    height, width = search.height, search.width
    found = search.found
    looked_for = [i for i, c in enumerate(candidates) if c.view is not None]
    free = picture[1].astype(np.float64)
    body = next((i for i in looked_for if candidates[i].role == "body"), None)
    if body is not None:
        # The body measures itself against the large pieces only: a white object must not
        # dispute white armour with it.
        rivals = [j for j in looked_for if candidates[j].role not in FREE_ROLES or j == body]
        laid = search.find(body, free, rivals)
        if laid is not None:
            free = free * (1 - np.clip(laid, 0, 1))
            # The collar: the top of the body on its axis, not the top of its box (a staff held
            # upright rises above the head).
            xc = round(width / 2 + found[body]["cx"] * height)
            reach = round(0.05 * height)
            column = laid[:, max(0, xc - reach) : xc + reach + 1].max(1) > 0.5
            if column.any():
                found[body]["collar"] = float(np.argmax(column) / height)
    rest = [i for i in looked_for if i != body]
    for i in rest:
        # Hair: only the cap counts. Long strands are redrawn their own way from one picture to
        # the next, and weigh enough to throw off the size of everything; only what is above the
        # collar is compared. A whole head likewise (long hair, a hood or a scarf fall on the
        # shoulders, where the body already took the place), and it is compared with the whole
        # picture, not with what the body left.
        role = candidates[i].role
        hairline = None
        if body is not None and found[body] and role in ("hair", "head_hair"):
            hairline = round((found[body].get("collar", found[body]["top"]) + 0.03) * height)
        whole = picture[1].astype(np.float64) if role == "head_hair" else free
        search.find(i, whole, rest, hairline)
    head = next((i for i in rest if candidates[i].role == "head"), None)
    hair = next((i for i in rest if candidates[i].role == "hair"), None)
    if (
        head is not None
        and hair is not None
        and found[hair]
        and found[hair]["iou"] >= FIT_MIN
        and (not found[head] or found[head]["iou"] < FIT_MIN)
    ):
        search.find_bald_head(head, hair)
    return found
