"""Laying the source picture onto the texture: masks, weights, blend, acceptance, palette."""

from __future__ import annotations

import math

import numpy as np
import pytest
import torch
from PIL import Image
from shapes import figure

from glaise_shape import reproject
from glaise_shape.align import local_align
from glaise_shape.camera import Fit, Surface, framing, start
from glaise_shape.rasterise import interpolate, rasterise_uv
from glaise_shape.reproject import Texels, View, match_palette, material_clash, project

SIZE = 256  # the projection's drawing, smaller than the worker's to keep the tests fast


def square(side, depth=0.0, colour=(0.8, 0.2, 0.2)):
    """A square facing +Z (display axes) at `depth`: (vertices, faces, colours)."""
    half = side / 2
    vertices = torch.tensor(
        [[-half, -half, depth], [half, -half, depth], [half, half, depth], [-half, half, depth]]
    )
    return vertices, torch.tensor([[0, 1, 2], [0, 2, 3]]), torch.tensor([colour] * 4)


def scene(*parts):
    vertices, faces, colours, offset = [], [], [], 0
    for part_vertices, part_faces, part_colours in parts:
        vertices.append(part_vertices)
        faces.append(part_faces + offset)
        colours.append(part_colours)
        offset += len(part_vertices)
    return Surface(vertices=torch.cat(vertices), faces=torch.cat(faces), colours=torch.cat(colours))


def picture_of(surface, settings, size=SIZE):
    """What a camera sees of a surface, cut out: [size, size, 4]."""
    drawing = surface.draw(settings, size)
    return torch.cat([surface.colour(drawing), drawing.covered.float().unsqueeze(-1)], dim=-1)


def texels_at(points, normals, colour=(0.7, 0.25, 0.25)):
    points = torch.tensor(points, dtype=torch.float32)
    normals = torch.tensor(normals, dtype=torch.float32).expand(len(points), 3).clone()
    return Texels(positions=points, normals=normals, colours=torch.tensor([colour] * len(points)))


def front():
    return Fit(settings=start(0.0, 0.0), iou=1.0)


# ─── Masks and weights ──────────────────────────────────────────────────────────────────────────


def test_what_the_picture_shows_squarely_takes_its_colour_and_what_is_hidden_does_not():
    # A large square, and a smaller one in front of its middle.
    surface = scene(square(1.4), square(0.5, depth=0.3, colour=(0.9, 0.3, 0.3)))
    picture = picture_of(surface, front().settings)
    texels = texels_at(
        [
            [0.0, 0.0, 0.3],  # middle of the near square
            [0.55, 0.0, 0.0],  # the large square, beside the near one
            [0.0, 0.0, 0.0],  # the large square, hidden by the near one
            [0.55, 0.0, 0.0],  # the same point, but turned away from the camera (see below)
            [5.0, 0.0, 0.0],  # outside the picture
            [0.24, 0.0, 0.3],  # the edge of the near square: a depth jump
        ],
        [0.0, 0.0, 1.0],
    )
    texels.normals[3] = torch.tensor([0.0, 0.0, -1.0])
    colours, weights = project(surface, front(), picture, texels, SIZE)
    assert weights[0] > 0.95 and weights[1] > 0.95
    assert colours[0].tolist() == pytest.approx([0.9, 0.3, 0.3], abs=0.02)
    assert colours[1].tolist() == pytest.approx([0.8, 0.2, 0.2], abs=0.02)
    assert weights[2:].tolist() == [0.0, 0.0, 0.0, 0.0]


def test_a_strand_close_before_the_skin_hides_it():
    # A model of size 1.4, and a thin plate (a strand of hair) 2 % of it before its middle: about
    # 3 cm on a character. The skin behind must not take the strand's colour.
    strand = square(0.3, depth=0.03, colour=(0.05, 0.05, 0.05))
    surface = scene(square(1.4), strand)
    picture = picture_of(surface, front().settings)
    texels = texels_at([[0.0, 0.0, 0.0], [0.0, 0.0, 0.03], [0.5, 0.0, 0.0]], [0.0, 0.0, 1.0])
    _, weights = project(surface, front(), picture, texels, SIZE)
    assert float(weights[0]) == 0.0  # the skin behind the strand
    assert float(weights[1]) > 0.95  # the strand itself
    assert float(weights[2]) > 0.95  # the skin beside it


def test_the_depth_jump_is_judged_on_the_size_of_the_part_drawn():
    # A strand 0.03 before the skin: 2 % of a whole model of size 1.4, not a jump there; 11 % of a
    # head drawn alone, of size 0.28, where its edge must not take the picture.
    whole = scene(square(1.4), square(0.3, depth=0.03))
    head = scene(square(0.28), square(0.06, depth=0.03))
    whole_edge = texels_at([[0.148, 0.0, 0.03]], [0.0, 0.0, 1.0])
    head_edge = texels_at([[0.0295, 0.0, 0.03]], [0.0, 0.0, 1.0])
    _, on_whole = project(whole, front(), picture_of(whole, front().settings), whole_edge, SIZE)
    zoomed = Fit(settings=start(0.0, 0.0) + torch.tensor([0, 0, 0, math.log(4.0), 0, 0]), iou=1.0)
    _, on_head = project(head, zoomed, picture_of(head, zoomed.settings), head_edge, SIZE)
    assert float(on_whole[0]) > 0.5
    assert float(on_head[0]) == 0.0
    assert reproject._extent(head) == pytest.approx(0.28)
    assert reproject._extent(whole) == pytest.approx(1.4)


def test_the_edge_of_the_picture_s_silhouette_gives_nothing():
    surface = scene(square(1.4))
    picture = picture_of(surface, front().settings)
    picture[:, : SIZE // 2, 3] = 0.0  # the left half of the subject is not in the picture
    texels = texels_at([[-0.3, 0.0, 0.0], [0.0, 0.0, 0.0], [0.3, 0.0, 0.0]], [0.0, 0.0, 1.0])
    _, weights = project(surface, front(), picture, texels, SIZE)
    assert weights[0] == 0.0 and weights[1] == 0.0  # outside, and on the edge
    assert weights[2] > 0.95


@pytest.mark.parametrize("cosine, expected", [(0.3, 0.0), (0.575, 0.5), (0.9, 1.0)])
def test_the_facing_ramp_goes_from_nothing_at_040_to_everything_at_075(cosine, expected):
    # At the worker's size: on a small drawing a steep slope already looks like a depth jump.
    size = 1024
    # A square turned about the vertical axis: it faces the camera with this cosine.
    angle = math.acos(cosine)
    vertices, faces, colours = square(1.4)
    turn = torch.tensor(
        [[math.cos(angle), 0, math.sin(angle)], [0, 1, 0], [-math.sin(angle), 0, math.cos(angle)]]
    )
    surface = Surface(vertices=vertices @ turn.T, faces=faces, colours=colours)
    picture = picture_of(surface, front().settings, size)
    normal = (torch.tensor([0.0, 0.0, 1.0]) @ turn.T).tolist()
    _, weights = project(surface, front(), picture, texels_at([[0.0, 0.0, 0.0]], normal), size)
    assert float(weights[0]) == pytest.approx(expected, abs=0.03)


def test_a_picture_that_lacks_the_volume_s_hue_is_not_copied_on_a_grazing_surface():
    green, skin = torch.tensor([[0.2, 0.7, 0.2]]), torch.tensor([[0.9, 0.75, 0.7]])
    nothing_on_screen = torch.zeros(1)
    grazing, facing = torch.tensor([0.40]), torch.tensor([0.90])
    assert float(material_clash(skin, green, grazing, nothing_on_screen)) == pytest.approx(1.0)
    # Facing the camera, a texel only clashes where the loss covers a patch of the screen.
    assert float(material_clash(skin, green, facing, nothing_on_screen)) == 0.0
    assert float(material_clash(skin, green, facing, torch.tensor([0.6]))) == pytest.approx(0.6)
    # The same hue, lighter or darker, agrees; a volume without hue never clashes.
    assert float(material_clash(green * 1.2, green, grazing, nothing_on_screen)) == 0.0
    grey = torch.tensor([[0.5, 0.5, 0.5]])
    assert float(material_clash(skin, grey, grazing, nothing_on_screen)) == 0.0


def test_the_material_agreement_lowers_the_weight_where_the_picture_has_another_hue():
    surface = scene(square(1.4, colour=(0.2, 0.7, 0.2)))  # the volume is green...
    picture = picture_of(surface, front().settings)
    picture[..., :3] = torch.tensor([0.9, 0.75, 0.7])  # ...the picture shows skin
    texels = texels_at([[0.0, 0.0, 0.0]], [0.0, 0.0, 1.0], colour=(0.2, 0.7, 0.2))
    _, weights = project(surface, front(), picture, texels, SIZE)
    assert float(weights[0]) == 0.0


def test_the_local_alignment_finds_a_small_shift_of_the_features():
    generator = np.random.default_rng(0)
    noise = generator.random((64, 64)).astype(np.float32)
    features = np.kron(noise, np.ones((4, 4), dtype=np.float32))  # blobs of 4 pixels
    import cv2

    features = cv2.GaussianBlur(features, (0, 0), 2.0)
    render = np.repeat(features[..., None], 3, axis=2)
    shift = (4, -3)  # the picture shows each feature 4 px right and 3 px up of the render
    picture = np.roll(render, (shift[1], shift[0]), axis=(0, 1))
    opaque = np.ones((256, 256), dtype=np.float32)
    field = local_align(picture, opaque, render, opaque)
    middle = field[96:160, 96:160].reshape(-1, 2)
    assert np.median(middle, axis=0) == pytest.approx(shift, abs=1.0)
    still = local_align(render, opaque, render, opaque)
    assert float(np.abs(still).max()) < 0.5


# ─── Palette ────────────────────────────────────────────────────────────────────────────────────


def two_families(count=10_000):
    generator = torch.Generator().manual_seed(3)
    reds = torch.tensor([0.7, 0.2, 0.2]) + 0.02 * torch.randn(count, 3, generator=generator)
    blues = torch.tensor([0.2, 0.2, 0.7]) + 0.02 * torch.randn(count, 3, generator=generator)
    return torch.cat([reds, blues]).clamp(0, 1)


def test_the_palette_moves_each_family_by_its_own_shift_limited_and_softened():
    base = two_families()
    shift = torch.cat([torch.full((10_000, 1), 0.1), torch.full((10_000, 1), -0.3)])
    target = base + shift * torch.tensor([[1.0, 0.0, 0.0]])
    moved = match_palette(base, target, torch.ones(len(base), dtype=torch.bool))
    change = (moved - base).mean(dim=0)
    red_change = (moved[:10_000] - base[:10_000]).mean(dim=0)
    blue_change = (moved[10_000:] - base[10_000:]).mean(dim=0)
    assert red_change.tolist() == pytest.approx([0.8 * 0.1, 0.0, 0.0], abs=0.01)
    assert blue_change.tolist() == pytest.approx([-0.8 * 0.15, 0.0, 0.0], abs=0.01)  # limited
    assert float(change[1]) == pytest.approx(0.0, abs=1e-3)


def test_the_palette_is_learnt_where_the_picture_is_sure_and_applied_everywhere():
    base = two_families()
    target = base + torch.tensor([0.1, 0.0, 0.0])
    sure = torch.zeros(len(base), dtype=torch.bool)
    sure[:6_000] = True  # reds only
    moved = match_palette(base, target, sure)
    assert float((moved[:10_000, 0] - base[:10_000, 0]).mean()) == pytest.approx(0.08, abs=0.01)
    assert torch.equal(match_palette(base, target, sure), moved)  # seeded: the same twice


def test_too_few_sure_texels_leave_the_colours_alone():
    base = two_families()
    sure = torch.zeros(len(base), dtype=torch.bool)
    sure[:4_999] = True
    assert match_palette(base, base + 0.1, sure) is base


# ─── The whole step ─────────────────────────────────────────────────────────────────────────────


def textured_figure(texture_size=128):
    """The test figure in TRELLIS.2's axes, with a UV layout (one tile per side) and texels."""
    display, faces, colours = figure(cuts=2)
    per_side = 9  # (cuts + 1) ** 2 vertices on each side, in order
    tiles = 5
    local = torch.tensor([[i / 2, j / 2] for j in range(3) for i in range(3)])
    uvs = []
    for side in range(len(display) // per_side):
        corner = torch.tensor([side % tiles, side // tiles], dtype=torch.float32) / tiles
        uvs.append(corner + (0.1 + 0.8 * local) / tiles)
    uvs = torch.cat(uvs)
    vertices = torch.stack([display[:, 0], -display[:, 2], display[:, 1]], dim=1)  # to TRELLIS.2
    face_map, weight_map = rasterise_uv(uvs, faces, texture_size)
    covered = face_map >= 0
    edge_a = vertices[faces[:, 1]] - vertices[faces[:, 0]]
    edge_b = vertices[faces[:, 2]] - vertices[faces[:, 0]]
    face_normals = torch.nn.functional.normalize(torch.linalg.cross(edge_a, edge_b), dim=1)
    texel_normals = face_normals[face_map[covered]]
    texel_positions = interpolate(vertices, faces, face_map, weight_map)
    texel_colours = interpolate(colours, faces, face_map, weight_map)
    texture = torch.zeros(texture_size, texture_size, 3)
    texture[covered] = texel_colours
    return vertices, faces, uvs, texture, texel_positions, texel_normals, texel_colours


def picture_of_figure(settings, stripes=True):
    """A cut-out picture of the figure from a camera, sharper than its bake: stripes in front."""
    display, faces, colours = figure(cuts=2)
    centre, scale = framing(display)
    surface = Surface(vertices=(display - centre) * scale, faces=faces, colours=colours)
    drawing = surface.draw(settings, SIZE)
    colour = surface.colour(drawing)
    if stripes:
        dark = torch.zeros(SIZE, SIZE, 1)
        dark[:, torch.arange(SIZE) % 8 < 4] = 1.0  # stripes of 4 pixels
        colour = colour * (1 - 0.3 * dark)
    pixels = torch.cat([colour, drawing.covered.float().unsqueeze(-1)], dim=-1)
    return Image.fromarray((pixels * 255).round().byte().numpy(), "RGBA")


def test_the_picture_is_laid_on_what_it_sees_and_the_rest_keeps_the_bake():
    vertices, faces, uvs, texture, positions, normals, colours = textured_figure()
    picture = picture_of_figure(torch.tensor([0.3, 0.15, math.log(4.0), 0.25, 0.0, 0.0]))
    result, facts = reproject.reproject(
        vertices, faces, uvs, texture, positions, normals, colours, picture, size=SIZE, fit_size=128
    )
    assert facts["accepted"] and facts["iou"] > 0.95
    assert facts["azimuth_degrees"] == pytest.approx(math.degrees(0.3), abs=3)
    assert facts["elevation_degrees"] == pytest.approx(math.degrees(0.15), abs=3)
    assert 0.02 < facts["coverage"] < 0.5
    assert facts["mirrored"] is False  # 17 degrees: frontal enough
    front = (normals[:, 1] < -0.9) & (positions[:, 2].abs() < 0.3) & (positions[:, 0].abs() < 0.15)
    back = normals[:, 1] > 0.9
    # In front, the stripes of the picture are now in the texture; behind, the bake, at most
    # moved by the palette.
    assert float(result[front].std(dim=0).max()) > 0.05
    assert float(colours[front].std(dim=0).max()) < 1e-6
    assert float((result[back] - colours[back]).abs().max()) <= 0.8 * 0.15 + 1e-5


def test_the_texture_is_left_alone_when_the_picture_is_not_of_this_model():
    vertices, faces, uvs, texture, positions, normals, colours = textured_figure()
    disc = Image.new("RGBA", (128, 128))
    disc.paste((255, 0, 0, 255), (0, 50, 128, 78))  # a flat bar: no camera makes the figure so
    result, facts = reproject.reproject(
        vertices, faces, uvs, texture, positions, normals, colours, disc, size=SIZE, fit_size=128
    )
    assert facts["accepted"] is False and facts["skipped"] == "low_overlap"
    assert facts["iou"] < reproject.MIN_IOU
    assert result is colours


def test_a_failure_keeps_the_bake_and_says_so(monkeypatch):
    vertices, faces, uvs, texture, positions, normals, colours = textured_figure(32)

    def broken(*_, **__):
        raise RuntimeError("out of memory")

    monkeypatch.setattr(reproject, "fit_and_project", broken)
    result, facts = reproject.reproject(
        vertices, faces, uvs, texture, positions, normals, colours, Image.new("RGBA", (8, 8))
    )
    assert result is colours and facts == {"accepted": False, "skipped": "error"}


def test_a_failure_is_raised_as_it_is_when_the_projection_is_required(monkeypatch):
    vertices, faces, uvs, texture, positions, normals, colours = textured_figure(32)

    def broken(*_, **__):
        raise RuntimeError("out of memory")

    monkeypatch.setattr(reproject, "fit_and_project", broken)
    with pytest.raises(RuntimeError, match="out of memory"):
        reproject.reproject(
            vertices,
            faces,
            uvs,
            texture,
            positions,
            normals,
            colours,
            Image.new("RGBA", (8, 8)),
            required=True,
        )


def fake_views(monkeypatch, views):
    """`fit_and_project` replaced: it returns the given views in turn and records its starts."""
    starts = []

    def fit_and_project(surface, rgba, texels, from_, *_):
        starts.append(from_)
        return views[len(starts) - 1]

    monkeypatch.setattr(reproject, "fit_and_project", fit_and_project)
    return starts


def view(iou, azimuth, colour, weights):
    count = len(weights)
    return View(
        colours=torch.tensor([colour] * count),
        weights=torch.tensor(weights),
        iou=iou,
        azimuth=azimuth,
        elevation=10.0,
        settings=torch.tensor([math.radians(azimuth), math.radians(10.0), 0, 0, 0, 0]),
    )


def run_with_views(monkeypatch, views, texels=2):
    vertices, faces, uvs, texture, positions, normals, _ = textured_figure(32)
    colours = torch.full((texels, 3), 0.5)
    starts = fake_views(monkeypatch, views)
    picture = Image.new("RGBA", (8, 8))
    texel_positions, texel_normals = positions[:texels], normals[:texels]
    result, facts = reproject.reproject(
        vertices, faces, uvs, texture, texel_positions, texel_normals, colours, picture
    )
    return result, facts, starts


@pytest.mark.parametrize("iou, accepted", [(0.839, False), (0.84, True)])
def test_the_picture_is_used_from_an_overlap_of_084(monkeypatch, iou, accepted):
    result, facts, _ = run_with_views(monkeypatch, [view(iou, 5.0, (1.0, 0.0, 0.0), [1.0, 0.0])])
    assert facts["accepted"] is accepted
    assert facts["iou"] == iou and facts["azimuth_degrees"] == 5.0
    assert facts["elevation_degrees"] == 10.0
    if accepted:
        assert result[0].tolist() == [1.0, 0.0, 0.0]  # weight 1: the picture
        assert facts["coverage"] == 0.5 and facts["mirrored"] is False
    else:
        assert result.tolist() == [[0.5] * 3] * 2 and facts["skipped"] == "low_overlap"


def test_a_subject_seen_from_the_side_also_gets_the_flipped_picture_on_its_other_flank(
    monkeypatch,
):
    primary = view(0.92, 30.0, (1.0, 0.0, 0.0), [1.0, 0.0])
    flipped = view(0.86, -28.0, (0.0, 0.0, 1.0), [0.0, 1.0])
    result, facts, starts = run_with_views(monkeypatch, [primary, flipped])
    assert starts[1] == ((pytest.approx(-math.radians(30.0)), pytest.approx(math.radians(10.0))),)
    assert facts["mirrored"] is True
    assert result[0].tolist() == [1.0, 0.0, 0.0]
    # Weight 0.9 for the flipped picture, 0.1 left to the bake (grey).
    assert result[1].tolist() == pytest.approx([0.05, 0.05, 0.95])


@pytest.mark.parametrize(
    "flipped",
    [
        view(0.83, -28.0, (0.0, 0.0, 1.0), [0.0, 1.0]),  # below 0.84
        view(0.85, -28.0, (0.0, 0.0, 1.0), [0.0, 1.0]),  # more than 0.08 below the primary
        view(0.95, 28.0, (0.0, 0.0, 1.0), [0.0, 1.0]),  # the same side again
    ],
)
def test_a_flipped_picture_that_does_not_hold_is_not_used(monkeypatch, flipped):
    primary = view(0.94, 30.0, (1.0, 0.0, 0.0), [1.0, 0.0])
    result, facts, _ = run_with_views(monkeypatch, [primary, flipped])
    assert facts["accepted"] is True and facts["mirrored"] is False
    assert result[1].tolist() == [0.5, 0.5, 0.5]


def test_a_frontal_picture_is_not_flipped(monkeypatch):
    _, facts, starts = run_with_views(monkeypatch, [view(0.95, 19.9, (1.0, 0, 0), [1.0, 0.0])])
    assert len(starts) == 1 and facts["mirrored"] is False


def test_skipped_facts_name_the_reason():
    assert reproject.skipped("no_cut_out") == {"accepted": False, "skipped": "no_cut_out"}
