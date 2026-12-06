"""The vertex normals and the row lookup of the export."""

from __future__ import annotations

import math

import pytest
import torch

from glaise_shape.export import rows_in, vertex_normals


def sphere(rings: int = 12, segments: int = 24):
    """A latitude-longitude sphere of radius 1 (one vertex per pole), triangles facing out."""
    points = [(0.0, 0.0, 1.0)]
    for ring in range(1, rings):
        phi = math.pi * ring / rings
        for segment in range(segments):
            theta = 2 * math.pi * segment / segments
            points.append(
                (
                    math.sin(phi) * math.cos(theta),
                    math.sin(phi) * math.sin(theta),
                    math.cos(phi),
                )
            )
    points.append((0.0, 0.0, -1.0))
    south = len(points) - 1

    def at(ring, segment):
        return 1 + (ring - 1) * segments + segment % segments

    faces = []
    for s in range(segments):
        faces.append((0, at(1, s), at(1, s + 1)))
        faces.append((south, at(rings - 1, s + 1), at(rings - 1, s)))
    for ring in range(1, rings - 1):
        for s in range(segments):
            a, b, c, d = at(ring, s), at(ring, s + 1), at(ring + 1, s + 1), at(ring + 1, s)
            faces += [(a, d, c), (a, c, b)]
    return torch.tensor(points), torch.tensor(faces)


def test_a_triangle_in_the_xy_plane_facing_plus_z_gets_that_normal_at_every_vertex():
    vertices = torch.tensor([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    result = vertex_normals(vertices, torch.tensor([[0, 1, 2]]))
    assert torch.allclose(result, torch.tensor([[0.0, 0.0, 1.0]] * 3), atol=1e-6)


def test_a_sphere_gets_normals_that_point_out_from_its_centre():
    vertices, faces = sphere()
    result = vertex_normals(vertices, faces)
    assert (result.norm(dim=1) - 1.0).abs().max() < 1e-5
    # On the unit sphere the direction of a vertex is the vertex itself.
    facing = (result * vertices).sum(dim=1)
    angle = torch.rad2deg(torch.arccos(facing.clamp(-1.0, 1.0)))
    assert float(angle.max()) < 10.0


def test_a_large_triangle_outweighs_the_sliver_that_shares_its_vertex():
    # The two triangles meet at vertex 0: one has an area of 0.5, the other of 0.0005.
    vertices = torch.tensor(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.1, 0.0, 0.0], [0.0, 0.0, 0.01]]
    )
    faces = torch.tensor([[0, 1, 2], [0, 3, 4]])
    result = vertex_normals(vertices, faces)
    # The normal is unit, so its z component is the cosine of the angle to (0, 0, 1).
    assert float(torch.rad2deg(torch.arccos(result[0, 2]))) < 1.0


def test_three_points_on_one_line_get_no_normal_and_no_nan():
    vertices = torch.tensor([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0]])
    result = vertex_normals(vertices, torch.tensor([[0, 1, 2]]))
    assert result.tolist() == [[0.0, 0.0, 0.0]] * 3
    assert not bool(torch.isnan(result).any())


def test_a_sliver_too_small_for_single_precision_still_gets_a_unit_normal():
    # An area of 5e-15: single precision would round the cross product away.
    vertices = torch.tensor([[0.0, 0.0, 0.0], [1e-7, 0.0, 0.0], [0.0, 1e-7, 0.0]])
    result = vertex_normals(vertices, torch.tensor([[0, 1, 2]]))
    assert (result.norm(dim=1) - 1.0).abs().max() < 1e-5
    assert torch.allclose(result, torch.tensor([[0.0, 0.0, 1.0]] * 3), atol=1e-5)


def test_the_normals_keep_the_shape_and_dtype_of_the_vertices_and_leave_the_inputs_alone():
    vertices, faces = sphere()
    kept_vertices, kept_faces = vertices.clone(), faces.clone()
    vertices, faces = vertices.float(), faces.int()  # int32 faces are as valid as int64 ones
    result = vertex_normals(vertices, faces)
    assert result.shape == vertices.shape and result.dtype == torch.float32
    assert torch.equal(vertices, kept_vertices)
    assert torch.equal(faces, kept_faces)


def test_every_row_of_wanted_is_found():
    table = torch.arange(15, dtype=torch.float32).reshape(5, 3)
    assert rows_in(table, table[[3, 0, 3]]).tolist() == [3, 0, 3]


def test_where_the_table_holds_equal_rows_the_first_one_is_given():
    table = torch.tensor([[1.0, 2.0], [3.0, 4.0], [1.0, 2.0], [3.0, 4.0]])
    wanted = torch.tensor([[3.0, 4.0], [1.0, 2.0]])
    assert rows_in(table, wanted).tolist() == [1, 0]


def test_a_row_the_table_does_not_hold_is_an_error_that_says_how_many_are_missing():
    table = torch.tensor([[0.0, 1.0], [2.0, 3.0]])
    wanted = torch.tensor([[0.0, 1.0], [9.0, 9.0], [8.0, 8.0]])
    with pytest.raises(ValueError, match=r"^2 of 3 rows are not in the table$"):
        rows_in(table, wanted)


def test_a_permutation_of_a_thousand_random_rows_is_found_back():
    torch.manual_seed(0)
    table = torch.rand(1000, 3)
    wanted = table[torch.randperm(1000)]
    assert torch.equal(table[rows_in(table, wanted)], wanted)


def test_vertices_renumbered_after_some_were_dropped_are_found_again():
    torch.manual_seed(1)
    table = torch.rand(50, 3)
    kept = torch.tensor([i for i in range(50) if i not in (7, 20)])
    assert rows_in(table, table[kept]).tolist() == kept.tolist()
