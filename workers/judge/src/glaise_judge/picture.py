"""Preparing a picture for the vision model."""

from __future__ import annotations

import base64
import contextlib
import io
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from glaise_worker import InvalidParams

# Larger pictures cost the model more tokens without showing it more of what it judges.
MAX_SIDE = 1024
# Transparent areas are shown on a light neutral grey: left alone they would reach the model as
# black, and it would judge a background that is not there.
BACKDROP = (235, 235, 235)


# A board of views holds twelve small pictures: reduced like one picture, each view would keep
# too little to show a seam or a missing finger.
BOARD_MAX_SIDE = 2048


def as_jpeg(path: Path, max_side: int = MAX_SIDE, name: str = "image") -> bytes:
    """The picture as an opaque JPEG whose longest side is at most `max_side`.

    `name` is the parameter the path came from, for the message of a refusal.
    """
    try:
        with Image.open(path) as opened:
            _turn_upright(opened)
            picture = opened.convert("RGBA") if _has_alpha(opened) else opened.convert("RGB")
    except (UnidentifiedImageError, OSError) as error:
        raise InvalidParams(
            f"`{name}`: `{path.name}` is not a picture this worker can read"
        ) from error
    if picture.mode == "RGBA":
        flat = Image.new("RGB", picture.size, BACKDROP)
        flat.paste(picture, mask=picture.getchannel("A"))
        picture = flat
    picture.thumbnail((max_side, max_side))
    buffer = io.BytesIO()
    picture.save(buffer, "JPEG", quality=92)
    return buffer.getvalue()


def _turn_upright(picture: Image.Image) -> None:
    """Turn the picture, in place, the way its camera says it was held.

    Cameras store the rotation beside the pixels. A note that cannot be read is ignored: the
    pixels are fine, and the picture is then used as it is stored.
    """
    with contextlib.suppress(Exception):
        ImageOps.exif_transpose(picture, in_place=True)


def _has_alpha(picture: Image.Image) -> bool:
    return picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info


def data_url(jpeg: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
