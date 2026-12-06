"""The camera of the source picture: its matrix, the drawing it makes, and finding it again."""

from __future__ import annotations

import math

import pytest
import torch
from shapes import figure

from glaise_shape import camera
from glaise_shape.camera import (
    Surface,
    camera_matrix,
    compass,
    draw,
    fit_camera,
    framing,
    start,
    to_clip,
    to_display,
)


def screen(points, settings):
    """Normalised device coordinates of [N, 3] points."""
    matrix, _ = camera_matrix(settings)
    clip = to_clip(points, matrix)
    return clip[:, :3] / clip[:, 3:4]


def test_display_axes_are_x_z_minus_y_and_keep_handedness():
    vectors = torch.tensor([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])
    assert to_display(vectors).tolist() == [[1, 0, 0], [0, 0, -1], [0, 1, 0]]
    turned = to_display(vectors)
    assert float(torch.det(turned)) == pytest.approx(1.0)  # a rotation, nothing mirrored


def test_framing_centres_the_box_and_makes_its_largest_side_one():
    points = torch.tensor([[1.0, 2.0, 3.0], [3.0, 3.0, 3.5]])
    centre, scale = framing(points)
    framed = (points - centre) * scale
    assert centre.tolist() == [2.0, 2.5, 3.25]
    assert float((framed.max(0).values - framed.min(0).values).max()) == pytest.approx(1.0)


def test_from_the_front_x_is_right_y_is_up_and_the_eye_is_on_plus_z():
    settings = start(0.0, 0.0)
    _, eye = camera_matrix(settings)
    assert eye.tolist() == pytest.approx([0.0, 0.0, 4.0], abs=1e-6)
    origin, right, up = screen(torch.tensor([[0.0, 0, 0], [0.2, 0, 0], [0, 0.2, 0]]), settings)
    assert origin[:2].tolist() == pytest.approx([0.0, 0.0], abs=1e-6)
    assert float(right[0]) > 0 and float(right[1]) == pytest.approx(0.0, abs=1e-6)
    assert float(up[1]) > 0 and float(up[0]) == pytest.approx(0.0, abs=1e-6)
    # Field of view of 30 degrees: a point at the edge of the view lands on the edge.
    edge = torch.tensor([[4.0 * math.tan(math.radians(15)), 0.0, 0.0]])
    assert float(screen(edge, settings)[0, 0]) == pytest.approx(1.0, abs=1e-5)


def test_azimuth_moves_the_camera_towards_plus_x_and_elevation_raises_it():
    _, eye = camera_matrix(start(math.pi / 2, 0.0))
    assert eye.tolist() == pytest.approx([4.0, 0.0, 0.0], abs=1e-5)
    # From the +X side, the front (+Z) of the model is on the left of the picture.
    assert float(screen(torch.tensor([[0.0, 0.0, 0.3]]), start(math.pi / 2, 0.0))[0, 0]) < 0
    _, eye = camera_matrix(start(0.0, math.radians(30)))
    assert eye.tolist() == pytest.approx([0.0, 2.0, 4.0 * math.cos(math.radians(30))], abs=1e-5)


def test_zoom_and_shift_act_on_the_picture_after_the_perspective():
    points = torch.tensor([[0.1, -0.2, 0.05], [-0.3, 0.25, -0.1]])
    plain = screen(points, start(0.3, 0.2))
    moved = start(0.3, 0.2)
    moved[3], moved[4], moved[5] = math.log(1.5), 0.1, -0.05
    framed = screen(points, moved)
    assert framed[:, 0].tolist() == pytest.approx((plain[:, 0] * 1.5 + 0.1).tolist(), abs=1e-5)
    assert framed[:, 1].tolist() == pytest.approx((plain[:, 1] * 1.5 - 0.05).tolist(), abs=1e-5)
    assert framed[:, 2].tolist() == pytest.approx(plain[:, 2].tolist(), abs=1e-6)  # same depth


def test_the_matrix_is_invertible_and_brings_points_back():
    settings = torch.tensor([0.4, -0.3, math.log(3.5), 0.2, 0.05, 0.1])
    matrix, _ = camera_matrix(settings)
    points = torch.rand(20, 3, generator=torch.Generator().manual_seed(0)) - 0.5
    clip = to_clip(points, matrix)
    back = clip.double() @ torch.linalg.inv(matrix.double()).T
    assert torch.allclose((back[:, :3] / back[:, 3:]).float(), points, atol=1e-5)


def test_a_drawing_gives_the_nearest_triangle_and_depths_in_device_coordinates():
    # Two squares facing the camera, the nearer one smaller: it hides the middle of the other.
    far = torch.tensor([[-0.4, -0.4, 0.0], [0.4, -0.4, 0.0], [0.4, 0.4, 0.0], [-0.4, 0.4, 0.0]])
    near = far * torch.tensor([0.5, 0.5, 0.0]) + torch.tensor([0.0, 0.0, 0.3])
    vertices = torch.cat([far, near])
    faces = torch.tensor([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]])
    settings = start(0.0, 0.0)
    matrix, _ = camera_matrix(settings)
    drawing = draw(to_clip(vertices, matrix), faces, 64)
    assert int(drawing.face[32, 32]) in (2, 3)  # the near square
    assert int(drawing.face[32, 22]) in (0, 1)  # the far square, beside the near one
    assert int(drawing.face[0, 0]) == -1 and float(drawing.depth[0, 0]) == 1.0
    expected = screen(torch.tensor([[0.0, 0.0, 0.3]]), settings)[0, 2]
    assert float(drawing.depth[32, 32]) == pytest.approx(float(expected), abs=1e-5)


def test_the_weights_are_corrected_for_perspective_and_find_each_pixel_back():
    # A square seen at a slant: interpolated positions must project back to the pixel centres.
    vertices = torch.tensor(
        [[-0.5, -0.5, -0.4], [0.5, -0.5, 0.4], [0.5, 0.5, 0.4], [-0.5, 0.5, -0.4]]
    )
    faces = torch.tensor([[0, 1, 2], [0, 2, 3]])
    settings = start(0.0, 0.0)
    matrix, _ = camera_matrix(settings)
    size = 48
    drawing = draw(to_clip(vertices, matrix), faces, size)
    rows, columns = torch.nonzero(drawing.covered, as_tuple=True)
    points = drawing.interpolate(vertices)[rows, columns]
    found = screen(points, settings)
    assert torch.allclose(found[:, 0], (columns.float() + 0.5) / size * 2 - 1, atol=1e-4)
    assert torch.allclose(found[:, 1], 1 - (rows.float() + 0.5) / size * 2, atol=1e-4)


def test_a_textured_surface_reads_its_texture_where_it_is_drawn():
    vertices = torch.tensor(
        [[-0.5, -0.5, 0.0], [0.5, -0.5, 0.0], [0.5, 0.5, 0.0], [-0.5, 0.5, 0.0]]
    )
    faces = torch.tensor([[0, 1, 2], [0, 2, 3]])
    uvs = torch.tensor([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    texture = torch.zeros(2, 2, 3)
    texture[0, :, 0] = 1.0  # v < 0.5: red; the lower half of the square (y < 0)
    texture[1, :, 2] = 1.0  # v > 0.5: blue
    surface = Surface(vertices=vertices, faces=faces, uvs=uvs, texture=texture)
    drawing = surface.draw(start(0.0, 0.0), 32)
    colour = surface.colour(drawing)
    assert colour[20, 16].tolist() == pytest.approx([1.0, 0.0, 0.0])  # below the middle
    assert colour[11, 16].tolist() == pytest.approx([0.0, 0.0, 1.0])
    assert colour[0, 0].tolist() == [0.0, 0.0, 0.0]


def test_the_compass_finds_the_bottom_of_a_bowl_and_never_moves_the_distance():
    target = torch.tensor([0.3, -0.2, 9.0, 0.15, -0.05, 0.07])
    weights = torch.tensor([1.0, 2.0, 1.0, 3.0, 5.0, 5.0])

    def bowl(settings):
        return float((weights * (settings - target) ** 2).sum())

    first = start(0.0, 0.1)
    found, value, tries = compass(bowl, first)
    assert float(found[2]) == float(first[2])
    for index in (0, 1, 3, 4, 5):
        assert float(found[index]) == pytest.approx(float(target[index]), abs=3e-3)
    assert value == pytest.approx(bowl(found))
    assert 10 < tries < 2000


def test_the_compass_keeps_the_elevation_within_its_limit():
    found, _, _ = compass(lambda settings: -float(settings[1]), start(0.0, 1.3))
    assert float(found[1]) <= camera.MAX_ELEVATION


def coloured_figure():
    vertices, faces, colours = figure()
    centre, scale = framing(vertices)
    return Surface(vertices=(vertices - centre) * scale, faces=faces, colours=colours)


def picture_from(surface, settings, size=256):
    drawing = surface.draw(settings, size)
    return torch.cat([surface.colour(drawing), drawing.covered.float().unsqueeze(-1)], dim=-1)


@pytest.mark.parametrize("azimuth", [0.35, -0.5, 0.9])
def test_the_camera_of_a_picture_of_the_model_is_found_again(azimuth):
    surface = coloured_figure()
    truth = torch.tensor([azimuth, 0.2, math.log(4.0), 0.3, 0.05, -0.03])
    fit = fit_camera(surface, picture_from(surface, truth), size=128)
    assert math.degrees(float(fit.settings[0]) - azimuth) == pytest.approx(0.0, abs=3.0)
    assert math.degrees(float(fit.settings[1]) - 0.2) == pytest.approx(0.0, abs=3.0)
    assert fit.iou > 0.95


def test_a_dense_mesh_is_fitted_on_its_simplified_copy_and_judged_on_itself(monkeypatch):
    surface = coloured_figure()
    truth = torch.tensor([0.35, 0.2, math.log(4.0), 0.3, 0.05, -0.03])
    picture = picture_from(surface, truth)
    calls = []

    def simplify(vertices, faces, target):
        calls.append((len(faces), target))
        return vertices, faces  # the "copy" is the mesh itself

    monkeypatch.setattr(camera, "PROXY_ABOVE", 10)
    monkeypatch.setattr(camera, "PROXY_FACES", 7)
    fit = fit_camera(surface, picture, simplify=simplify, size=128)
    assert calls == [(len(surface.faces), 7)]
    assert fit.iou > 0.95


def test_a_failed_simplification_falls_back_to_the_full_mesh(monkeypatch):
    surface = coloured_figure()
    picture = picture_from(surface, torch.tensor([0.3, 0.2, math.log(4.0), 0.3, 0.0, 0.0]))

    def simplify(*_):
        raise RuntimeError("out of memory")

    monkeypatch.setattr(camera, "PROXY_ABOVE", 10)
    assert fit_camera(surface, picture, simplify=simplify, size=128).iou > 0.95


def test_an_empty_picture_is_an_error():
    surface = coloured_figure()
    with pytest.raises(ValueError, match="empty"):
        fit_camera(surface, torch.zeros(64, 64, 4), size=64)
