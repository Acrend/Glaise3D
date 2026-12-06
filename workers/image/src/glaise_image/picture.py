"""The source picture of an edit, a character sheet or a piece, as the model receives it."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

# A cut-out picture is laid on white, as the prototype did: the model never sees a transparent
# pixel, whose colour underneath is arbitrary (often black).
BACKGROUND = (255, 255, 255)


def open_reference(path: Path) -> Image.Image:
    """The picture in RGB, with any transparency laid on the background."""
    with Image.open(path) as picture:
        picture.load()
        if picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info:
            rgba = picture.convert("RGBA")
            flat = Image.new("RGB", rgba.size, BACKGROUND)
            flat.paste(rgba, mask=rgba.getchannel("A"))
            return flat
        return picture.convert("RGB")
