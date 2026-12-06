"""What a camera around a mesh can see, on boxes small enough to reason about."""

from __future__ import annotations

import torch
from shapes import box, joined

from glaise_shape import hidden

# A cube whose eight corners are shared by its twelve triangles: a closed skin.
CUBE_FACES = [
    (0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
    (2, 3, 7), (2, 7, 6), (1, 2, 6), (1, 6, 5), (0, 4, 7), (0, 7, 3),
]  # fmt: skip


def seen(vertices, faces, **options):
    options = {"views": 60, "size": 96, "rings": 0, **options}
    return hidden.visible_faces(vertices, faces, **options)


def test_a_box_inside_a_closed_box_is_never_seen():
    outer = box((-1, -1, -1), (1, 1, 1))
    inner = box((-0.5, -0.5, -0.5), (0.5, 0.5, 0.5))
    vertices, faces, _ = joined(outer, inner)

    mask = seen(vertices, faces)

    assert mask[: len(outer[1])].all()
    assert not mask[len(outer[1]) :].any()


def test_an_opening_shows_what_is_behind_it():
    outer_vertices, outer_faces, outer_colours = box((-1, -1, -1), (1, 1, 1))
    lid = 2  # `box` builds two triangles per side, +X first: the next two are the -X side
    without_lid = torch.cat([outer_faces[:lid], outer_faces[lid + 2 :]])
    open_box = (outer_vertices, without_lid, outer_colours)
    inner = box((-0.5, -0.5, -0.5), (0.5, 0.5, 0.5))
    vertices, faces, _ = joined(open_box, inner)

    mask = seen(vertices, faces, views=200, size=128)

    assert mask[len(open_box[1]) :].any()


def test_the_seen_triangles_take_their_neighbours_with_them(monkeypatch):
    # A strip of four triangles in a row, of which the cameras see the first one only.
    vertices = torch.tensor(
        [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0), (2, 0, 0), (2, 1, 0)], dtype=torch.float32
    )
    faces = torch.tensor([(0, 1, 2), (1, 3, 2), (1, 4, 3), (4, 5, 3)])

    def first_only(xy, depth, faces, size):
        return torch.tensor([[0, -1], [-1, -1]]), None

    monkeypatch.setattr(hidden, "rasterise_view", first_only)
    assert seen(vertices, faces, rings=0).tolist() == [True, False, False, False]
    assert seen(vertices, faces, rings=1).tolist() == [True, True, True, False]
    assert seen(vertices, faces, rings=2).tolist() == [True, True, True, True]


def test_the_pictures_grow_with_the_mesh_up_to_a_limit():
    assert hidden.view_size(100_000) == hidden.VIEW_SIZE
    assert hidden.view_size(hidden.REFERENCE_FACES) == hidden.VIEW_SIZE
    assert hidden.VIEW_SIZE < hidden.view_size(3_000_000) < hidden.MAX_VIEW_SIZE
    assert hidden.view_size(12_000_000) == hidden.MAX_VIEW_SIZE
    assert hidden.ring_count(100_000) == hidden.RINGS
    assert hidden.ring_count(12_000_000) > hidden.RINGS


def test_the_directions_are_unit_vectors_all_around():
    found = torch.tensor(hidden.directions(160))
    assert torch.allclose(found.norm(dim=1), torch.ones(160), atol=1e-6)
    assert found.mean(dim=0).abs().max() < 0.02


def test_a_closed_skin_has_no_open_edge():
    assert hidden.open_edge_count(torch.tensor(CUBE_FACES)) == 0


def test_an_opening_is_counted_by_its_rim():
    without_one_triangle = torch.tensor(CUBE_FACES[1:])
    without_one_side = torch.tensor(CUBE_FACES[2:])
    assert hidden.open_edge_count(without_one_triangle) == 3
    assert hidden.open_edge_count(without_one_side) == 4
    assert hidden.open_edge_count(torch.zeros((0, 3), dtype=torch.long)) == 0


def test_neighbours_that_disagree_on_the_outside_are_counted():
    assert hidden.misoriented_edge_count(torch.tensor(CUBE_FACES)) == 0
    a, b, c = CUBE_FACES[0]
    flipped = torch.tensor([(a, c, b), *CUBE_FACES[1:]])
    assert hidden.misoriented_edge_count(flipped) == 3
    assert hidden.misoriented_edge_count(torch.zeros((0, 3), dtype=torch.long)) == 0


def test_the_largest_loose_piece_always_stays():
    # 64 equal pieces of two triangles: each holds 1.6 % of the surface, under a limit of 2 %.
    areas = torch.full((128,), 0.5)
    pieces = torch.arange(128) // 2
    limit = hidden.loose_piece_limit(areas, pieces, 0.02 * float(areas.sum()))
    assert limit == 0.5
    # One body and its crumbs: the limit asked for is kept.
    areas = torch.tensor([10.0, 10.0, 0.01, 0.01])
    pieces = torch.tensor([0, 0, 1, 2])
    assert hidden.loose_piece_limit(areas, pieces, 0.2) == 0.2
    assert hidden.loose_piece_limit(torch.zeros(0), torch.zeros(0, dtype=torch.long), 0.2) == 0.2
