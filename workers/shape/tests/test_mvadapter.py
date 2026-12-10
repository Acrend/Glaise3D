"""MV-Adapter's reference, geometric conditioning, and canvas on the CPU."""

from __future__ import annotations

import numpy as np
import pytest
import torch
from PIL import Image
from test_repaint import cube

from glaise_shape import mvadapter, repaint


def cut_out():
    image = Image.new("RGBA", (140, 110))
    image.paste((225, 75, 35, 255), (10, 20, 110, 70))
    return image


def test_reference_centres_the_alpha_crop_at_ninety_percent_on_grey():
    reference = mvadapter.reference(cut_out())
    assert reference.mode == "RGB" and reference.size == (768, 768)
    width, height = int(768 * 0.9), int(768 * 0.9 / 2)
    x, y = (768 - width) // 2, (768 - height) // 2
    expected = np.full((768, 768, 3), 127, dtype=np.uint8)
    expected[y : y + height, x : x + width] = (225, 75, 35)
    np.testing.assert_array_equal(np.asarray(reference), expected)


def test_reference_requires_a_visible_subject():
    with pytest.raises(ValueError, match="visible subject"):
        mvadapter.reference(Image.new("RGBA", (16, 16)))


def test_prepare_encodes_world_positions_and_normals_on_a_half_grey_background(tmp_path):
    side = 64
    painter = mvadapter.Painter(mvadapter.Folders(tmp_path, tmp_path, tmp_path))
    positions, normals, faces, _ = cube()
    frame = repaint.frame_for(positions, 0, painter.rig)
    shown = painter.prepare(positions, normals, faces, frame, cut_out(), side)

    control = shown.control
    assert control.shape == (6, 6, side, side)
    assert control.dtype == torch.float32 and control.device.type == "cpu"
    assert float(control.min()) == 0 and float(control.max()) == 1
    # The reference is as large as the views, as upstream prepares it.
    assert shown.picture.mode == "RGB" and shown.picture.size == (side, side)
    # The box projects inside the border in all six views.
    torch.testing.assert_close(control[:, :, 0, :], torch.full_like(control[:, :, 0, :], 0.5))
    torch.testing.assert_close(control[:, :, :, 0], torch.full_like(control[:, :, :, 0], 0.5))
    centre = control[0, :, side // 2, side // 2]
    np.testing.assert_allclose(centre[:3], [0.5, 0, 0.5], atol=0.01)
    torch.testing.assert_close(centre[3:], torch.tensor([0.5, 0, 0.5]))


def test_the_painter_offers_one_pass_and_keeps_view_order_in_the_canvas(tmp_path):
    painter = mvadapter.Painter(mvadapter.Folders(tmp_path, tmp_path, tmp_path))
    assert painter.passes(True) == painter.passes(False) == (mvadapter.PAINT,)
    painted = np.broadcast_to(np.arange(6, dtype=np.uint8)[:, None, None, None], (6, 3, 3, 3))
    canvas = painter.canvas(painted)
    assert canvas.shape == (6, 9, 3)
    np.testing.assert_array_equal(canvas[1::3, 1::3, 0], [[0, 1, 2], [3, 4, 5]])
