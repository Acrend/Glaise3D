"""Preparing the picture TRELLIS.2 reads: is it already cut out, and where is the subject.

TRELLIS.2 wants a square picture of the subject alone on black, filling the frame. Three lessons
of the prototype are kept here:

- A picture is "already cut out" only when a real share of it is transparent. Some image models
  write RGBA files that are opaque but for a few pixels; TRELLIS.2's own test (one pixel that is
  not opaque) then skipped the cut-out, and the background went into the 3D model.
- The subject is cropped *before* the picture is reduced. Upstream reduces first: a character
  that fills half of the frame reached the model with half of its pixels.
- A picture with nothing in it is refused with a sentence, not with an index error.

Only Pillow and numpy are needed, so all of this is covered by the unit tests.
"""

from __future__ import annotations

import contextlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from glaise_worker import InvalidParams

# What the model was trained on, and the most a source picture is allowed to be before it is
# reduced (a 100-megapixel photograph would only slow the cut-out down).
MODEL_SIDE = 1024
LARGEST_SOURCE_SIDE = 4096
# Below this share of clearly transparent pixels, an alpha channel is not a cut-out.
MIN_TRANSPARENT_SHARE = 0.02
# A pixel belongs to the subject when it is at least this opaque (TRELLIS.2's own threshold).
SUBJECT_ALPHA = 0.8 * 255
# The cut-out kept to be projected onto the texture is as sharp as the source allows, up to this
# side (the prototype's).
KEPT_CUT_OUT_SIDE = 2048


def open_picture(path: Path) -> Image.Image:
    """Read a picture as RGB or RGBA, upright, and no larger than `LARGEST_SOURCE_SIDE`."""
    try:
        image = Image.open(path)
        image.load()
    except (OSError, ValueError) as error:
        raise InvalidParams(f"`image`: {path.name} is not a picture that can be read") from error
    _turn_upright(image)
    image = image.convert(
        "RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB"
    )
    largest = max(image.size)
    if largest > LARGEST_SOURCE_SIDE:
        scale = LARGEST_SOURCE_SIDE / largest
        size = (round(image.width * scale), round(image.height * scale))
        image = image.resize(size, Image.Resampling.LANCZOS)
    return image


def _turn_upright(picture: Image.Image) -> None:
    """Turn the picture, in place, the way its camera says it was held.

    Cameras store the rotation beside the pixels. A note that cannot be read is ignored: the
    pixels are fine.
    """
    with contextlib.suppress(Exception):
        ImageOps.exif_transpose(picture, in_place=True)


def is_cut_out(image: Image.Image) -> bool:
    """True when the picture's own transparency already isolates a subject."""
    if image.mode != "RGBA":
        return False
    alpha = np.asarray(image)[:, :, 3]
    return float((alpha < 128).mean()) >= MIN_TRANSPARENT_SHARE


def frame_subject(cut_out: Image.Image, side: int = MODEL_SIDE, *, pad: float = 1.0) -> Image.Image:
    """From a cut-out RGBA picture, the square RGB picture the model reads.

    The square is that of `subject_square`, reduced to `side` at most. The colours are multiplied
    by the transparency, which leaves the subject on black.
    """
    square = subject_square(cut_out, pad=pad)
    if square.width > side:
        square = square.resize((side, side), Image.Resampling.LANCZOS)

    pixels = np.asarray(square).astype(np.float32) / 255
    on_black = pixels[:, :, :3] * pixels[:, :, 3:4]
    return Image.fromarray((on_black * 255).round().astype(np.uint8), "RGB")


def kept_cut_out(cut_out: Image.Image, side: int = KEPT_CUT_OUT_SIDE) -> Image.Image:
    """The RGBA square of the subject, reduced to `side` at most: what the export projects.

    The square stays tight around the subject, including when Pixal3D reads a padded frame.
    """
    square = subject_square(cut_out)
    if square.width > side:
        square = square.resize((side, side), Image.Resampling.LANCZOS)
    return square


def subject_square(cut_out: Image.Image, *, pad: float = 1.0) -> Image.Image:
    """The RGBA square centred on the subject and as large as its longest side.

    It may reach outside the picture, where it is transparent.
    """
    alpha = np.asarray(cut_out)[:, :, 3]
    rows, columns = np.nonzero(alpha > SUBJECT_ALPHA)
    if len(rows) == 0:
        raise InvalidParams("`image`: no subject was found in the picture")
    centre_x = (int(columns.min()) + int(columns.max()) + 1) / 2
    centre_y = (int(rows.min()) + int(rows.max()) + 1) / 2
    extent = max(int(columns.max()) - int(columns.min()), int(rows.max()) - int(rows.min())) + 1
    # Round the corner once and add the extent: rounding both ends could make the box one pixel
    # wider or narrower than it is tall (halves round to even), and the picture must be square.
    extent = round(extent * pad)
    left = round(centre_x - extent / 2)
    top = round(centre_y - extent / 2)
    box = (left, top, left + extent, top + extent)
    return cut_out.crop(box)
