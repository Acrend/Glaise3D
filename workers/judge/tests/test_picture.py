"""The picture as the model receives it."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from glaise_judge import picture
from glaise_worker import InvalidParams


def opened(jpeg: bytes) -> Image.Image:
    return Image.open(io.BytesIO(jpeg))


def test_a_large_picture_is_reduced_and_keeps_its_proportions(tmp_path):
    Image.new("RGB", (3000, 1500), (10, 200, 10)).save(tmp_path / "big.png")
    result = opened(picture.as_jpeg(tmp_path / "big.png"))
    assert (result.format, result.mode, result.size) == ("JPEG", "RGB", (1024, 512))


def test_a_small_picture_is_not_enlarged(tmp_path):
    Image.new("RGB", (64, 48), (10, 200, 10)).save(tmp_path / "small.png")
    assert opened(picture.as_jpeg(tmp_path / "small.png")).size == (64, 48)


def test_the_exif_orientation_is_applied(tmp_path):
    source = Image.new("RGB", (40, 20))
    source.paste((200, 20, 20), (0, 0, 16, 16))  # a solid corner survives JPEG compression
    exif = Image.Exif()
    exif[0x0112] = 6  # to be shown rotated 90 degrees clockwise
    source.save(tmp_path / "phone.png", exif=exif)

    result = opened(picture.as_jpeg(tmp_path / "phone.png"))
    assert result.size == (20, 40)
    assert result.getpixel((19, 0)) == pytest.approx((200, 20, 20), abs=3)


def test_a_broken_exif_block_does_not_refuse_the_picture(tmp_path):
    Image.new("RGB", (40, 20)).save(tmp_path / "broken.png", exif=b"not a TIFF header")
    assert opened(picture.as_jpeg(tmp_path / "broken.png")).size == (40, 20)


def test_transparent_areas_are_shown_on_light_grey_not_on_black(tmp_path):
    Image.new("RGBA", (32, 32), (255, 0, 0, 0)).save(tmp_path / "clear.png")
    pixel = opened(picture.as_jpeg(tmp_path / "clear.png")).getpixel((16, 16))
    assert all(abs(value - 235) <= 3 for value in pixel)


def test_a_file_that_is_not_a_picture_is_refused_as_a_bad_parameter(tmp_path):
    (tmp_path / "image.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    with pytest.raises(InvalidParams, match=r"`image\.svg` is not a picture"):
        picture.as_jpeg(tmp_path / "image.svg")


def test_the_data_url_says_it_is_a_jpeg():
    assert picture.data_url(b"abc") == "data:image/jpeg;base64,YWJj"
