"""Opening, judging and framing the source picture."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from glaise_shape import picture
from glaise_worker import InvalidParams


def rgba(width: int, height: int, transparent_share: float) -> Image.Image:
    """An RGBA picture whose first rows (the given share of them) are fully transparent."""
    pixels = np.full((height, width, 4), 255, dtype=np.uint8)
    pixels[: round(height * transparent_share), :, 3] = 0
    return Image.fromarray(pixels, "RGBA")


def test_a_picture_without_alpha_is_not_cut_out():
    assert not picture.is_cut_out(Image.new("RGB", (10, 10), "white"))


def test_an_opaque_rgba_picture_is_not_cut_out():
    assert not picture.is_cut_out(rgba(10, 10, 0))


def test_one_percent_of_transparent_pixels_is_not_a_cut_out():
    assert not picture.is_cut_out(rgba(100, 100, 0.01))


def test_half_transparent_is_a_cut_out():
    assert picture.is_cut_out(rgba(100, 100, 0.5))


def test_only_clearly_transparent_pixels_count():
    pixels = np.full((10, 10, 4), 255, dtype=np.uint8)
    pixels[:, :, 3] = 200  # translucent everywhere, never transparent
    assert not picture.is_cut_out(Image.fromarray(pixels, "RGBA"))
    pixels[:, :, 3] = 100
    assert picture.is_cut_out(Image.fromarray(pixels, "RGBA"))


# ─── open_picture ───────────────────────────────────────────────────────────────────────────────


def test_a_plain_picture_opens_as_rgb(tmp_path):
    Image.new("L", (8, 6), 100).save(tmp_path / "grey.png")
    opened = picture.open_picture(tmp_path / "grey.png")
    assert (opened.mode, opened.size) == ("RGB", (8, 6))


def test_the_exif_orientation_is_applied(tmp_path):
    source = Image.new("RGB", (40, 20), "black")
    source.putpixel((0, 0), (255, 0, 0))  # top-left as stored
    exif = Image.Exif()
    exif[0x0112] = 6  # to be shown rotated 90 degrees clockwise
    source.save(tmp_path / "phone.png", exif=exif)
    opened = picture.open_picture(tmp_path / "phone.png")
    assert opened.size == (20, 40)
    assert opened.getpixel((19, 0)) == (255, 0, 0)  # top-left went to top-right


def test_a_broken_exif_block_does_not_refuse_the_picture(tmp_path):
    Image.new("RGB", (40, 20)).save(tmp_path / "broken.png", exif=b"not a TIFF header")
    opened = picture.open_picture(tmp_path / "broken.png")
    assert (opened.mode, opened.size) == ("RGB", (40, 20))


def test_a_palette_png_with_transparency_becomes_rgba(tmp_path):
    source = Image.new("P", (4, 4), 0)
    source.putpalette([255, 0, 0, 0, 255, 0] + [0] * 250 * 3 + [0] * 0)
    source.putpixel((1, 1), 1)
    source.save(tmp_path / "palette.png", transparency=0)  # index 0 is see-through
    opened = picture.open_picture(tmp_path / "palette.png")
    assert opened.mode == "RGBA"
    assert opened.getpixel((0, 0))[3] == 0
    assert opened.getpixel((1, 1)) == (0, 255, 0, 255)


def test_a_huge_picture_is_reduced_to_4096_keeping_its_proportions(tmp_path):
    Image.new("RGB", (8192, 2048), "white").save(tmp_path / "big.png")
    assert picture.open_picture(tmp_path / "big.png").size == (4096, 1024)
    Image.new("RGB", (4096, 100), "white").save(tmp_path / "limit.png")
    assert picture.open_picture(tmp_path / "limit.png").size == (4096, 100)  # not touched


def test_what_is_not_a_picture_is_refused_with_the_parameter_named(tmp_path):
    (tmp_path / "notes.png").write_text("not an image")
    with pytest.raises(InvalidParams, match="`image`"):
        picture.open_picture(tmp_path / "notes.png")
    (tmp_path / "empty.png").write_bytes(b"")
    with pytest.raises(InvalidParams, match="`image`"):
        picture.open_picture(tmp_path / "empty.png")


# ─── frame_subject ──────────────────────────────────────────────────────────────────────────────


def subject_picture(size, box, colour=(255, 255, 255)):
    """A transparent picture with one opaque rectangle `box` = (left, top, right, bottom)."""
    pixels = np.zeros((size[1], size[0], 4), dtype=np.uint8)
    left, top, right, bottom = box
    pixels[top:bottom, left:right] = (*colour, 255)
    return Image.fromarray(pixels, "RGBA")


def lit(framed: Image.Image) -> np.ndarray:
    return np.asarray(framed).sum(axis=2) > 0


def test_the_subject_is_centred_in_a_square_picture():
    framed = picture.frame_subject(subject_picture((500, 400), (60, 100, 160, 140)))  # 100 x 40
    assert framed.mode == "RGB" and framed.width == framed.height
    rows, columns = np.nonzero(lit(framed))
    assert (columns.min(), columns.max()) == (0, framed.width - 1)  # the long side fills the frame
    assert abs((rows.min() + rows.max() + 1) / 2 - framed.height / 2) <= 1  # centred the other way


def test_a_small_subject_in_a_large_picture_is_not_blurred_down():
    framed = picture.frame_subject(subject_picture((3000, 3000), (1000, 500, 1300, 800)))
    # Reducing the whole 3000 px picture to 1024 first would leave about 100 px of subject.
    assert abs(framed.width - 300) <= 2 and framed.width == framed.height
    assert lit(framed).mean() > 0.95
    assert framed.getpixel((150, 150)) == (255, 255, 255)  # no softening of the pixels


def test_a_subject_larger_than_the_model_side_is_reduced_to_it():
    framed = picture.frame_subject(subject_picture((2500, 2500), (200, 300, 2200, 2300)))
    assert framed.size == (1024, 1024)
    assert framed.getpixel((512, 512)) == (255, 255, 255)
    assert picture.frame_subject(subject_picture((900, 900), (0, 0, 800, 800)), side=256).size == (
        256,
        256,
    )


def test_the_colours_are_multiplied_by_the_transparency():
    pixels = np.zeros((60, 60, 4), dtype=np.uint8)
    pixels[20:40, 20:40] = (200, 100, 50, 255)  # the subject
    pixels[25:30, 25:30] = (
        200,
        200,
        200,
        100,
    )  # translucent inside it (below the subject threshold)
    pixels[50:55, 50:55] = (255, 255, 255, 0)  # white but invisible, outside the frame
    framed = picture.frame_subject(Image.fromarray(pixels, "RGBA"))
    assert framed.size == (20, 20)
    assert framed.getpixel((0, 0)) == (200, 100, 50)  # opaque: colour kept
    assert framed.getpixel((5, 5)) == (round(200 * 100 / 255),) * 3  # translucent: on black
    transparent = np.zeros((10, 10, 4), dtype=np.uint8)
    transparent[:, :] = (255, 255, 255, 0)
    transparent[4:6, 4:6] = (9, 9, 9, 255)
    framed = picture.frame_subject(Image.fromarray(transparent, "RGBA"))
    assert framed.size == (2, 2) and framed.getpixel((0, 0)) == (9, 9, 9)


def test_a_subject_at_the_border_is_still_centred_and_square():
    framed = picture.frame_subject(subject_picture((300, 300), (0, 0, 100, 40)))
    assert framed.width == framed.height == 100
    rows, columns = np.nonzero(lit(framed))
    assert (columns.min(), columns.max()) == (0, 99)
    assert abs((rows.min() + rows.max() + 1) / 2 - 50) <= 1


@pytest.mark.parametrize("width", range(1, 9))
@pytest.mark.parametrize("height", range(1, 9))
def test_the_frame_is_square_whatever_the_parity_of_the_subject(width, height):
    framed = picture.frame_subject(subject_picture((40, 40), (11, 13, 11 + width, 13 + height)))
    assert framed.width == framed.height == max(width, height)
    assert int(lit(framed).sum()) == width * height  # nothing cut off, nothing invented


def test_a_picture_with_no_subject_is_refused_with_a_sentence():
    with pytest.raises(InvalidParams, match="no subject"):
        picture.frame_subject(Image.new("RGBA", (50, 50), (255, 255, 255, 0)))
    faint = Image.new("RGBA", (50, 50), (255, 255, 255, 150))  # translucent: below the threshold
    with pytest.raises(InvalidParams, match="`image`"):
        picture.frame_subject(faint)
