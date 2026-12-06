"""Colours of a textured mesh: hue, saturation and value, and the texel under a UV coordinate.

Ported from the prototype (`services/web/pieces.py`: `_hsv`, `couleurs`).
"""

from __future__ import annotations

from typing import Any

import numpy as np

# A UV coordinate is wrapped into the texture with this modulus, not 1, so that a coordinate of
# exactly 1.0 stays on the last texel instead of jumping back to the first one.
UV_WRAP = 1.0000001


def hsv(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Hue in degrees, saturation and value of an RGB array in 0..1 (last axis: channels)."""
    top, bottom = rgb.max(-1), rgb.min(-1)
    spread = np.maximum(top - bottom, 1e-6)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    hue = np.where(
        top == r,
        ((g - b) / spread) % 6,
        np.where(top == g, (b - r) / spread + 2, (r - g) / spread + 4),
    )
    return hue * 60.0, (top - bottom) / np.maximum(top, 1e-6), top


def hue_distance(hue: np.ndarray, reference: float) -> np.ndarray:
    """Distance in degrees between hues, on the colour wheel (0 to 180)."""
    return np.abs(signed_hue_offset(hue, reference))


def signed_hue_offset(hue: Any, reference: float) -> Any:
    """How far `hue` is from `reference`, in degrees from -180 to 180."""
    return (hue - reference + 180.0) % 360.0 - 180.0


def base_colour_texture(mesh: Any) -> tuple[np.ndarray, np.ndarray] | None:
    """The UV coordinates and the base colour texture (RGB, 0..1) of a mesh, when it has both.

    None when the mesh has no texture that can be read per vertex.
    """
    uv = getattr(mesh.visual, "uv", None)
    texture = getattr(getattr(mesh.visual, "material", None), "baseColorTexture", None)
    if uv is None or texture is None or len(uv) != len(mesh.vertices):
        return None
    pixels = np.asarray(texture.convert("RGB"), dtype=np.float32) / 255.0
    return np.asarray(uv, dtype=np.float64), pixels


def texels_at(pixels: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """The texel nearest to each UV coordinate (any leading shape, last axis U and V)."""
    height, width = pixels.shape[:2]
    x = np.clip((uv[..., 0] % UV_WRAP) * (width - 1), 0, width - 1).round().astype(int)
    y = np.clip((1 - uv[..., 1] % UV_WRAP) * (height - 1), 0, height - 1).round().astype(int)
    return pixels[y, x]


def vertex_colours(mesh: Any) -> np.ndarray | None:
    """The colour of each vertex of a textured mesh (RGB, 0..1), or None without a texture."""
    found = base_colour_texture(mesh)
    if found is None:
        return None
    uv, pixels = found
    return texels_at(pixels, uv)
