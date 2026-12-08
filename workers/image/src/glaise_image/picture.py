"""The source picture of an edit, a character sheet or a piece, as the model receives it."""

from __future__ import annotations

import contextlib
from pathlib import Path

from PIL import Image, ImageOps

# A cut-out picture is laid on white, as the prototype did: the model never sees a transparent
# pixel, whose colour underneath is arbitrary (often black).
BACKGROUND = (255, 255, 255)


def open_reference(path: Path) -> Image.Image:
    """The picture in RGB, with any transparency laid on the background."""
    with Image.open(path) as picture:
        picture.load()
        _turn_upright(picture)
        if picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info:
            rgba = picture.convert("RGBA")
            flat = Image.new("RGB", rgba.size, BACKGROUND)
            flat.paste(rgba, mask=rgba.getchannel("A"))
            return flat
        return picture.convert("RGB")


def _turn_upright(picture: Image.Image) -> None:
    """Turn the picture, in place, the way its camera says it was held.

    Cameras store the rotation beside the pixels. A note that cannot be read is ignored: the
    pixels are fine, and the picture is then used as it is stored.
    """
    with contextlib.suppress(Exception):
        ImageOps.exif_transpose(picture, in_place=True)
