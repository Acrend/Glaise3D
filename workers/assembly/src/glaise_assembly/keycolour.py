"""The key colour of a hair mannequin: what to remove from a hair piece, and what to repair.

A hairstyle is drawn on a featureless mannequin head painted in a bright colour that the
character does not wear (without a head inside, the 3D model makes only the front half of the
wig). The 3D model of that piece carries the mannequin too: its faces must go, the fringes of key
colour at the edge of the strands must take the hair's colour, and the reflection of the key in
the hair (olive backs of blond hair, green threads between strands) must be pulled back.

The palette of the piece itself, read from its cutout once the mannequin is removed, tells the
hair from the mannequin where the colour alone does not.

Ported from the prototype (`services/web/pieces.py`: `CLES`, `est_cle`, `palette`,
`du_mannequin`, `sans_reflet`, `sans_cle`). Thresholds are the prototype's, measured on its
benches of 3 and 4 December 2026 (see the comments).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from .colours import base_colour_texture, hsv, hue_distance, signed_hue_offset, texels_at

# Key colours a mannequin can be painted in, and their hue in degrees. The names are the ones
# the image worker reports in the metadata of a hair piece (`key`), which a client passes on
# as it is.
KEYS = {"green": 120.0, "magenta": 300.0, "blue": 240.0}

# Side of the 3D colour table of a palette (12 levels per channel).
PALETTE_LEVELS = 12


@dataclass
class Palette:
    """The colours of a piece: a 12x12x12 table of RGB cells seen in its cutout (widened by one
    cell along each axis), and its dominant hue when it has one."""

    table: np.ndarray
    hue: float | None


def is_key(rgb: np.ndarray, key: str, wide: bool = False) -> np.ndarray:
    """True where a colour (RGB, 0..1) is the mannequin's. `wide` also takes its duller fringes,
    at the edge of the hair: within 42 degrees and saturation 0.3 instead of 30 and 0.5."""
    hue, saturation, value = hsv(np.asarray(rgb, dtype=np.float32))
    distance = hue_distance(hue, KEYS[key])
    return (
        (distance < (42 if wide else 30)) & (saturation > (0.3 if wide else 0.5)) & (value > 0.25)
    )


def palette(cutout: Path | None, key: str) -> Palette | None:
    """The colours of the piece itself, read in its cutout once the mannequin is removed.

    Pixels count when they are opaque (alpha > 0.6), not near the key hue (within 60 degrees and
    saturation above 0.12: the mannequin and its shadows) and not too dark (value > 0.22). Fewer
    than 50 such pixels: no palette. The dominant hue is the circular mean of the saturated ones
    (> 0.2), when there are more than 50: shadows of the hair keep it, the mannequin's hollows do
    not.
    """
    if not cutout:
        return None
    try:
        image = Image.open(cutout).convert("RGBA")
    except OSError:
        return None
    image.thumbnail((384, 384))
    pixels = np.asarray(image, dtype=np.float32) / 255.0
    hue, saturation, value = hsv(pixels[..., :3])
    near_key = (hue_distance(hue, KEYS[key]) < 60) & (saturation > 0.12)
    piece = (pixels[..., 3] > 0.6) & ~near_key & (value > 0.22)
    if piece.sum() < 50:
        return None
    last = PALETTE_LEVELS - 1
    cells = np.clip((pixels[..., :3][piece] * PALETTE_LEVELS).astype(int), 0, last)
    seen = np.zeros((PALETTE_LEVELS,) * 3, dtype=bool)
    seen[cells[:, 0], cells[:, 1], cells[:, 2]] = True
    widened = seen.copy()
    for axis in range(3):
        for step in (-1, 1):
            source = [slice(None)] * 3
            target = [slice(None)] * 3
            source[axis] = slice(0, last) if step == 1 else slice(1, PALETTE_LEVELS)
            target[axis] = slice(1, PALETTE_LEVELS) if step == 1 else slice(0, last)
            widened[tuple(target)] |= seen[tuple(source)]
    hues = hue[piece & (saturation > 0.2)]
    dominant = None
    if len(hues) > 50:
        radians = np.radians(hues)
        mean = np.arctan2(np.sin(radians).mean(), np.cos(radians).mean())
        dominant = float(np.degrees(mean) % 360)
    return Palette(widened, dominant)


def from_mannequin(colours: np.ndarray, key: str, pal: Palette | None) -> np.ndarray:
    """True where a colour of the 3D model (RGB, 0..1) comes from the mannequin.

    Its plain key colour (wide), or, when the palette of the piece is known: a hue within 40
    degrees of the key with saturation above 0.2; a pale tint on the key's side never seen by
    the image (under the bust, the back under the hair, which the 3D model makes a very pale
    green); or anything outside the palette that leans to the key hue or to the black of its
    hollows.
    """
    colours = np.asarray(colours, dtype=np.float32)
    plain_key = is_key(colours, key, wide=True)
    if pal is None:
        return plain_key
    last = PALETTE_LEVELS - 1
    cells = np.clip((colours * PALETTE_LEVELS).astype(int), 0, last)
    in_palette = pal.table[cells[..., 0], cells[..., 1], cells[..., 2]]
    hue, saturation, value = hsv(colours)
    to_key = hue_distance(hue, KEYS[key])
    near_key = (to_key < 60) & (saturation > 0.12)
    # The rim at the edge of the strands (hair and mannequin mixed): dark, but a strand in shadow
    # keeps the hair's hue, so it is not the mannequin.
    dark = value < 0.22
    if pal.hue is not None:
        dark &= ~((hue_distance(hue, pal.hue) < 30) & (saturation > 0.25) & (value > 0.06))
    # 45 degrees: wider, it bites into the olive back of blond hair (measured 4 December).
    pale = (to_key < 45) & (saturation > 0.06) & (saturation < 0.3) & (value > 0.4)
    if pal.hue is not None:
        pale &= hue_distance(hue, pal.hue) > 40
    return (
        plain_key | ((to_key < 40) & (saturation > 0.2)) | pale | (~in_palette & (near_key | dark))
    )


def without_reflection(rgba: np.ndarray, key: str, pal: Palette | None) -> np.ndarray:
    """A texture (uint8, H x W x 3 or more) of a piece worn by a mannequin, without the reflection
    of the key colour.

    Where the hue drifts from the piece's towards the key's (by more than 8 degrees and less than
    the distance between them plus 45), it is brought back to 8 degrees from the piece's hue;
    saturation and value are kept. Nothing is done without a known hue, or when the key is
    within 50 degrees of it (the drift could not be told from the hair itself).
    """
    if pal is None or pal.hue is None:
        return rgba
    towards = signed_hue_offset(KEYS[key], pal.hue)  # direction and distance to the key
    if abs(towards) < 50:
        return rgba
    side = np.sign(towards)
    out = rgba.copy()
    # Bands of 512 rows: a 4096 x 4096 texture in floats would not fit in memory at once.
    for row in range(0, out.shape[0], 512):
        pixels = out[row : row + 512, :, :3].astype(np.float32) / 255.0
        hue, saturation, value = hsv(pixels)
        drift = signed_hue_offset(hue, pal.hue) * side
        touched = (drift > 8) & (drift < abs(towards) + 45) & (saturation > 0.05) & (value > 0.04)
        if not touched.any():
            continue
        sector = ((pal.hue + side * 8.0) % 360.0) / 60.0
        chroma = value[touched] * saturation[touched]
        second = chroma * (1 - abs(sector % 2 - 1))
        floor = value[touched] - chroma
        channels = [
            (chroma, second, 0),
            (second, chroma, 0),
            (0, chroma, second),
            (0, second, chroma),
            (second, 0, chroma),
            (chroma, 0, second),
        ][int(sector) % 6]
        pixels[touched] = np.stack(
            [np.broadcast_to(np.asarray(c, np.float32), chroma.shape) + floor for c in channels], -1
        )
        out[row : row + 512, :, :3] = (pixels * 255.0 + 0.5).clip(0, 255).astype(np.uint8)
    return out


def faces_to_keep(mesh: Any, key: str, cutout: Path | None = None) -> np.ndarray:
    """The faces of a textured mesh that do not carry the mannequin's colour.

    The colour is read at the three corners and at the centre of each face; a face goes when two
    of the four samples or more are the mannequin's. Everything is kept when the mesh has no
    texture that can be read.
    """
    faces = np.asarray(mesh.faces)
    found = base_colour_texture(mesh)
    if found is None:
        return np.ones(len(faces), dtype=bool)
    uv, pixels = found
    corners = uv[faces]
    samples = np.concatenate([corners, corners.mean(1, keepdims=True)], 1)  # (faces, 4, 2)
    return from_mannequin(texels_at(pixels, samples), key, palette(cutout, key)).sum(1) < 2
