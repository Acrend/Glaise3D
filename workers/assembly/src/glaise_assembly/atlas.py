"""One texture atlas for several meshes: a vertical band per mesh, as wide as its share of the
surface, each mesh's own texture resized into its band.

No GPU and no rebaking: each piece keeps its texture. Before a texture is shrunk, the texels
that no triangle uses are filled from their neighbours (push-pull), or the background between
UV islands would bleed into their edges.

Ported from the prototype (`services/web/assemble.py`: `DEFAULTS`, `MODES`, `_couvert`,
`_rebouche`, and the bands of `assemble`).
"""

from __future__ import annotations

from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from .colours import UV_WRAP

# The texture maps an atlas can hold, their Pillow mode, and the colour of a band whose mesh has
# no such map (white, a neutral metallic-roughness, a flat normal).
MODES = {"baseColorTexture": "RGBA", "metallicRoughnessTexture": "RGB", "normalTexture": "RGB"}
DEFAULTS = {
    "baseColorTexture": (255, 255, 255, 255),
    "metallicRoughnessTexture": (255, 255, 0),
    "normalTexture": (128, 128, 255),
}
# Each band is at least this share of the atlas before the shares are made to add up.
MIN_SHARE = 1.0 / 16
# Margin inside each band, so that filtering does not bleed onto the next band.
PAD = 2
# Textures this small (a plain colour) are not worth filling.
SMALL_TEXTURE = 16


def coverage(uv: np.ndarray, faces: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    """Mask (H, W) of the texels that at least one triangle uses, in a texture of `size`
    (width, height)."""
    width, height = size
    image = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(image)
    points = np.empty((len(faces), 6), dtype=np.float32)
    u = np.clip(uv[:, 0] % UV_WRAP, 0, 1) * (width - 1)
    v = (1 - np.clip(uv[:, 1] % UV_WRAP, 0, 1)) * (height - 1)
    points[:, 0::2], points[:, 1::2] = u[faces], v[faces]
    for triangle in points.tolist():
        draw.polygon(triangle, fill=255, outline=255)
    return np.asarray(image) > 0


def push_pull(pixels: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Fill the texels outside the UV islands with the colour of the nearby islands.

    A pyramid of power-of-two levels: each level sums the masked colours and their counts by
    blocks of 2 x 2; going back down, a texel keeps the average of what it covers when it covers
    something, and takes its parent's otherwise. An exported texture keeps black, or anything,
    between its islands; shrunk as it is, a fur of thousands of tiny islands came out speckled
    with black (the prototype's orc, 3 December).
    """
    pixels = pixels.astype(np.float32)
    if pixels.ndim == 2:
        pixels = pixels[..., None]
    height, width = mask.shape
    side = 1 << int(np.ceil(np.log2(max(height, width))))
    total = np.zeros((side, side, pixels.shape[2]), np.float32)
    count = np.zeros((side, side), np.float32)
    total[:height, :width] = pixels * mask[..., None]
    count[:height, :width] = mask
    levels = [(total, count)]
    while levels[-1][1].shape[0] > 1:
        t, c = levels[-1]
        half = t.shape[0] // 2
        levels.append(
            (t.reshape(half, 2, half, 2, -1).sum((1, 3)), c.reshape(half, 2, half, 2).sum((1, 3)))
        )
    t, c = levels[-1]
    current = t / np.maximum(c, 1e-6)[..., None]
    for t, c in reversed(levels[:-1]):
        up = np.repeat(np.repeat(current, 2, 0), 2, 1)
        current = np.where((c > 0)[..., None], t / np.maximum(c, 1e-6)[..., None], up)
    return current[:height, :width]


def band_widths(areas: list[float], atlas: int) -> np.ndarray:
    """The width of each mesh's band: its share of the surface (at least 1/16), floored to the
    pixel; the last band takes what is left, so that the widths add up to the atlas."""
    area = np.array([max(a, 1e-9) for a in areas])
    share = np.maximum(area / area.sum(), MIN_SHARE)
    widths = np.floor(share / share.sum() * atlas).astype(int)
    widths[-1] = atlas - widths[:-1].sum()
    return widths


def build(
    parts: list[dict[str, Any]], atlas: int
) -> tuple[dict[str, Image.Image], list[np.ndarray], np.ndarray]:
    """The atlas sheets (one per kind of map that any part has; base colour always), the UV
    coordinates of each part moved into its band, and the band widths."""
    widths = band_widths([part["area"] for part in parts], atlas)
    starts = np.concatenate([[0], np.cumsum(widths)[:-1]])
    keys = [k for k in MODES if k == "baseColorTexture" or any(k in part["tex"] for part in parts)]
    sheets = {k: Image.new(MODES[k], (atlas, atlas), DEFAULTS[k]) for k in keys}
    moved = []
    for part, width, start in zip(parts, widths, starts, strict=True):
        width, start = int(width), int(start)
        inner = max(width - 2 * PAD, 1)
        masks: dict[Any, np.ndarray] = {}
        for k in keys:
            image = part["tex"].get(k)
            if image is None:
                sheets[k].paste(Image.new(MODES[k], (width, atlas), DEFAULTS[k]), (start, 0))
                continue
            image = image.convert(MODES[k])
            if part.get("uv_ok") and min(image.size) > SMALL_TEXTURE:
                if image.size not in masks:
                    masks[image.size] = coverage(part["uv"], part["f"], image.size)
                filled = push_pull(np.asarray(image), masks[image.size])
                image = Image.fromarray(filled.clip(0, 255).astype(np.uint8).squeeze(), MODES[k])
            # Channel by channel: Pillow premultiplies by alpha when it resizes RGBA, and the alpha
            # of exported textures is a material opacity, often zero on fur where the colour is
            # right (the prototype's orc, 3 December: a third of the body's vertices turned black).
            channels = [c.resize((inner, atlas), Image.Resampling.LANCZOS) for c in image.split()]
            image = Image.merge(MODES[k], channels)
            edge = image.resize(
                (width, atlas), Image.Resampling.NEAREST
            )  # the margin repeats the edge
            sheets[k].paste(edge, (start, 0))
            sheets[k].paste(image, (start + PAD, 0))
        uv = part["uv"].copy()
        uv[:, 0] = (start + PAD + np.clip(uv[:, 0] % UV_WRAP, 0, 1) * inner) / atlas
        uv[:, 1] = np.clip(uv[:, 1] % UV_WRAP, 0, 1)
        moved.append(uv)
    return sheets, moved, widths
