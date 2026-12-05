"""The texture rasteriser against a brute-force reference written for the test.

The reference loops over every texel and every triangle with exact rational arithmetic, so it
shares nothing with the vectorised implementation but the definition: a texel belongs to a
triangle when its centre is inside it, edges included, and where several triangles claim a texel
the highest index wins.
"""

from __future__ import annotations

import random
from fractions import Fraction

import pytest
import torch

from glaise_shape.rasterise import interpolate, rasterise_uv, rasterise_view, spread


def reference(uv: list[tuple[float, float]], faces: list[tuple[int, int, int]], size: int):
    """`(face, weights)` as nested lists, texel by texel."""
    face_map = [[-1] * size for _ in range(size)]
    weight_map = [[None] * size for _ in range(size)]
    for index, corners in enumerate(faces):
        (ax, ay), (bx, by), (cx, cy) = (
            (Fraction(uv[i][0]) * size, Fraction(uv[i][1]) * size) for i in corners
        )
        area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if area == 0:
            continue
        for row in range(size):
            for column in range(size):
                x, y = Fraction(2 * column + 1, 2), Fraction(2 * row + 1, 2)
                wa = ((bx - x) * (cy - y) - (by - y) * (cx - x)) / area
                wb = ((cx - x) * (ay - y) - (cy - y) * (ax - x)) / area
                wc = 1 - wa - wb
                if wa >= 0 and wb >= 0 and wc >= 0:
                    face_map[row][column] = index  # a later triangle overwrites an earlier one
                    weight_map[row][column] = (float(wa), float(wb), float(wc))
    return face_map, weight_map


def run(uv, faces, size, **options):
    return rasterise_uv(
        torch.tensor(uv, dtype=torch.float32),
        torch.tensor(faces, dtype=torch.long).reshape(-1, 3),
        size,
        **options,
    )


def assert_matches_reference(uv, faces, size, **options):
    face_map, weight_map = run(uv, faces, size, **options)
    expected_faces, expected_weights = reference(
        [tuple(torch.tensor(p, dtype=torch.float32).tolist()) for p in uv], faces, size
    )
    assert face_map.tolist() == expected_faces
    for row in range(size):
        for column in range(size):
            wanted = expected_weights[row][column]
            if wanted is None:
                assert weight_map[row, column].tolist() == [0.0, 0.0, 0.0]
            else:
                assert weight_map[row, column].tolist() == pytest.approx(wanted, abs=1e-5)
    return face_map, weight_map


def test_one_triangle_over_half_of_the_texture_covers_exactly_the_texels_inside():
    # Centres on the diagonal (column + row = 3) lie exactly on the hypotenuse: they are inside.
    face_map, _ = assert_matches_reference([(0, 0), (1, 0), (0, 1)], [(0, 1, 2)], 4)
    inside = {(r, c) for r in range(4) for c in range(4) if r + c <= 3}
    assert {(r, c) for r in range(4) for c in range(4) if face_map[r, c] == 0} == inside
    assert len(inside) == 10


def test_two_triangles_sharing_an_edge_cover_a_square_without_a_gap():
    uv = [(0, 0), (1, 0), (1, 1), (0, 1)]
    face_map, weights = assert_matches_reference(uv, [(0, 1, 2), (0, 2, 3)], 8)
    assert bool((face_map >= 0).all())
    # The diagonal is shared: its texels are claimed twice, and the higher index wins.
    assert all(face_map[i, i] == 1 for i in range(8))
    assert all(face_map[r, c] == 0 for r in range(8) for c in range(8) if c > r)
    assert all(face_map[r, c] == 1 for r in range(8) for c in range(8) if c < r)
    assert torch.allclose(weights.sum(dim=-1), torch.ones(8, 8))


def test_the_result_does_not_depend_on_the_winding_of_the_triangles():
    uv = [(0.1, 0.2), (0.9, 0.3), (0.4, 0.95)]
    anticlockwise, w1 = run(uv, [(0, 1, 2)], 16)
    clockwise, w2 = run(uv, [(0, 2, 1)], 16)
    assert anticlockwise.tolist() == clockwise.tolist()
    assert int((anticlockwise >= 0).sum()) > 20
    # The corners come in another order, so do the weights: corner 1 and 2 swap.
    assert torch.allclose(w1[..., [0, 1, 2]], w2[..., [0, 2, 1]], atol=1e-5)
    assert_matches_reference(uv, [(0, 2, 1)], 16)


def test_a_triangle_without_area_draws_nothing_and_breaks_nothing():
    uv = [(0.1, 0.1), (0.5, 0.5), (0.9, 0.9), (0.2, 0.7), (0.8, 0.7), (0.5, 0.2)]
    faces = [(0, 1, 2), (3, 3, 3)]  # collinear, and three times the same corner
    face_map, weights = run(uv, faces, 8)
    assert bool((face_map == -1).all()) and bool((weights == 0).all())
    assert not bool(torch.isnan(weights).any())
    # A healthy triangle next to them is still drawn.
    face_map, _ = assert_matches_reference(uv, [(0, 1, 2), (3, 4, 5)], 8)
    assert set(face_map.unique().tolist()) == {-1, 1}


def test_a_triangle_partly_outside_the_unit_square_is_clipped():
    uv = [(-0.5, -0.5), (1.5, -0.25), (0.25, 1.75)]
    face_map, _ = assert_matches_reference(uv, [(0, 1, 2)], 12)
    assert int((face_map >= 0).sum()) > 0


def test_a_triangle_covering_the_whole_square_covers_every_texel():
    face_map, _ = run([(-1, -1), (4, -1), (-1, 4)], [(0, 1, 2)], 8)
    assert bool((face_map == 0).all())


def test_a_triangle_fully_outside_draws_nothing():
    for uv in (
        [(2, 2), (3, 2), (2, 3)],
        [(-3, -3), (-2, -3), (-3, -2)],
        [(0.2, -2), (0.8, -2), (0.5, -1)],
    ):
        face_map, weights = run(uv, [(0, 1, 2)], 8)
        assert bool((face_map == -1).all()) and bool((weights == 0).all())


def test_a_triangle_smaller_than_a_texel_draws_only_if_it_holds_a_centre():
    # 4 x 4 texels: centres are at 0.125, 0.375, ...
    nothing = [(0.01, 0.01), (0.05, 0.01), (0.01, 0.05)]
    assert bool((run(nothing, [(0, 1, 2)], 4)[0] == -1).all())

    one = [(0.12, 0.12), (0.14, 0.12), (0.12, 0.14)]  # holds the centre (0.125, 0.125)
    face_map, weights = run(one, [(0, 1, 2)], 4)
    assert [tuple(i) for i in torch.nonzero(face_map >= 0).tolist()] == [(0, 0)]
    assert float(weights[0, 0].sum()) == pytest.approx(1.0, abs=1e-5)

    # Between two centres on a row: inside a texel's bounding box but holding no centre.
    between = [(0.2, 0.12), (0.3, 0.12), (0.25, 0.14)]
    assert bool((run(between, [(0, 1, 2)], 4)[0] == -1).all())


def test_a_budget_of_one_pair_gives_the_same_result():
    rng = random.Random(3)
    uv = [(rng.random(), rng.random()) for _ in range(30)]
    faces = [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(10)]
    default = run(uv, faces, 16)
    tiny = run(uv, faces, 16, max_pairs=1)
    assert default[0].tolist() == tiny[0].tolist()
    assert torch.equal(default[1], tiny[1])


@pytest.mark.parametrize("seed", range(4))
def test_random_triangles_match_the_reference_and_the_highest_index_wins(seed):
    rng = random.Random(seed)
    size = 24
    uv = [(rng.uniform(-0.2, 1.2), rng.uniform(-0.2, 1.2)) for _ in range(45)]
    faces = [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(15)]  # they overlap freely
    face_map, _ = assert_matches_reference(uv, faces, size)
    assert int((face_map >= 0).sum()) > size  # the draw is not trivial
    assert int(face_map.max()) >= 10  # and late triangles do appear
    assert_matches_reference(uv, faces, size, max_pairs=7)


def test_weights_are_non_negative_and_sum_to_one():
    rng = random.Random(11)
    uv = [(rng.random(), rng.random()) for _ in range(60)]
    faces = [(3 * i, 3 * i + 1, 3 * i + 2) for i in range(20)]
    face_map, weights = run(uv, faces, 32)
    covered = face_map >= 0
    assert bool(covered.any())
    assert float(weights.min()) >= 0
    assert torch.allclose(weights[covered].sum(dim=-1), torch.ones(int(covered.sum())), atol=1e-5)
    assert bool((weights[~covered] == 0).all())


def grid_mesh(n: int, jitter: float, seed: int):
    """An n x n grid of squares, two triangles each, with its inner corners shaken."""
    rng = random.Random(seed)
    points = []
    for j in range(n + 1):
        for i in range(n + 1):
            edge = i in (0, n) or j in (0, n)
            dx, dy = (
                (0, 0) if edge else (rng.uniform(-jitter, jitter), rng.uniform(-jitter, jitter))
            )
            points.append(((i + dx) / n, (j + dy) / n))
    faces = []
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            faces += [(a, a + 1, a + n + 2), (a, a + n + 2, a + n + 1)]
    return points, faces


@pytest.mark.parametrize("size", [16, 37])
def test_interpolating_the_uv_coordinates_gives_back_each_texel_centre(size):
    points, faces = grid_mesh(5, 0.05, seed=size)
    uv = torch.tensor(points, dtype=torch.float32)
    face_tensor = torch.tensor(faces)
    face_map, weights = rasterise_uv(uv, face_tensor, size)
    assert bool((face_map >= 0).all())  # the mesh tiles the whole square
    at_texels = interpolate(uv, face_tensor, face_map, weights)
    rows, columns = torch.nonzero(face_map >= 0, as_tuple=True)  # row-major, as documented
    centres = torch.stack([(columns + 0.5) / size, (rows + 0.5) / size], dim=1)
    assert at_texels.shape == (size * size, 2)
    assert torch.allclose(at_texels, centres, atol=1e-5)


def test_interpolation_works_on_random_overlapping_triangles_too():
    rng = random.Random(5)
    uv = torch.tensor([(rng.random(), rng.random()) for _ in range(30)])
    faces = torch.tensor([(3 * i, 3 * i + 1, 3 * i + 2) for i in range(10)])
    face_map, weights = rasterise_uv(uv, faces, 20)
    rows, columns = torch.nonzero(face_map >= 0, as_tuple=True)
    centres = torch.stack([(columns + 0.5) / 20, (rows + 0.5) / 20], dim=1)
    assert torch.allclose(interpolate(uv, faces, face_map, weights), centres, atol=1e-5)


def test_integer_faces_of_any_width_are_accepted():
    uv = torch.tensor([(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)])
    wide = rasterise_uv(uv, torch.tensor([[0, 1, 2]], dtype=torch.int32), 4)[0]
    narrow = rasterise_uv(uv, torch.tensor([[0, 1, 2]], dtype=torch.int64), 4)[0]
    assert wide.tolist() == narrow.tolist()


def test_no_faces_draws_nothing():
    uv = torch.tensor([(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)])
    face_map, weights = rasterise_uv(uv, torch.zeros((0, 3), dtype=torch.long), 8)
    assert face_map.shape == (8, 8) and bool((face_map == -1).all())
    assert weights.shape == (8, 8, 3) and bool((weights == 0).all())
    assert interpolate(uv, torch.zeros((0, 3), dtype=torch.long), face_map, weights).shape == (0, 2)


# ─── spread ─────────────────────────────────────────────────────────────────────────────────────


def painted_texture():
    """5 x 5, three channels, with two painted texels in the middle row."""
    texture = torch.zeros(5, 5, 3)
    covered = torch.zeros(5, 5, dtype=torch.bool)
    texture[2, 2] = torch.tensor([1.0, 0.0, 0.5])
    texture[2, 3] = torch.tensor([0.0, 1.0, 0.5])
    covered[2, 2] = covered[2, 3] = True
    texture[0, 0] = 0.9  # stale value under an uncovered texel: must never leak
    return texture, covered


def test_spread_leaves_painted_texels_unchanged():
    texture, covered = painted_texture()
    result = spread(texture, covered, texels=2)
    assert torch.equal(result[covered], texture[covered])


def test_spread_gives_an_empty_neighbour_the_mean_of_its_painted_neighbours():
    texture, covered = painted_texture()
    result = spread(texture, covered, texels=1)
    # (2, 1) touches only (2, 2); (1, 2) touches both painted texels.
    assert result[2, 1].tolist() == pytest.approx([1.0, 0.0, 0.5])
    assert result[1, 2].tolist() == pytest.approx([0.5, 0.5, 0.5])
    assert result[3, 4].tolist() == pytest.approx([0.0, 1.0, 0.5])


def test_spread_grows_one_texel_per_pass_and_then_takes_the_mean_colour():
    texture, covered = painted_texture()
    mean = [0.5, 0.5, 0.5]
    result = spread(texture, covered, texels=1)
    assert result[0, 0].tolist() == pytest.approx(mean)  # two texels away: out of reach
    assert result[4, 4].tolist() == pytest.approx(mean)
    two = spread(texture, covered, texels=2)
    # The second pass starts from the first: (1, 1) took the colour of (2, 2), so (0, 0) takes it.
    assert two[0, 0].tolist() == pytest.approx([1.0, 0.0, 0.5])
    # (0, 4) sees (1, 3) = mean of both and (1, 4) = the second colour.
    assert two[0, 4].tolist() == pytest.approx([0.25, 0.75, 0.5])
    assert float(two.max()) <= 1.0  # the stale 0.9 under an uncovered texel never shows


def test_spread_by_zero_texels_only_fills_with_the_mean():
    texture, covered = painted_texture()
    result = spread(texture, covered, texels=0)
    assert torch.equal(result[covered], texture[covered])
    assert result[0, 0].tolist() == pytest.approx([0.5, 0.5, 0.5])


def test_spread_with_nothing_painted_returns_the_input():
    texture = torch.rand(4, 4, 3)
    result = spread(texture, torch.zeros(4, 4, dtype=torch.bool), texels=3)
    assert torch.equal(result, texture)


def test_spread_works_for_one_channel_and_for_four():
    for channels in (1, 4):
        texture = torch.zeros(4, 4, channels)
        covered = torch.zeros(4, 4, dtype=torch.bool)
        texture[1, 1] = 0.25
        covered[1, 1] = True
        result = spread(texture, covered, texels=4)
        assert result.shape == (4, 4, channels)
        assert torch.allclose(result, torch.full((4, 4, channels), 0.25))


# ─── With a camera: the nearest triangle wins ────────────────────────────────────────────────────


def view(xy, depth, faces, size, **options):
    return rasterise_view(
        torch.tensor(xy, dtype=torch.float32),
        torch.tensor(depth, dtype=torch.float32),
        torch.tensor(faces, dtype=torch.long).reshape(-1, 3),
        size,
        **options,
    )


SQUARE = [(0, 0), (1, 0), (1, 1), (0, 1)]


def test_the_nearer_of_two_overlapping_triangles_is_drawn_whatever_their_order():
    # Two squares over the whole picture, one behind the other.
    xy = SQUARE + SQUARE
    depth = [5.0] * 4 + [2.0] * 4
    far, near = [(0, 1, 2), (0, 2, 3)], [(4, 5, 6), (4, 6, 7)]
    face_map, weights = view(xy, depth, far + near, 8)
    assert set(face_map.unique().tolist()) == {2, 3}
    face_map, _ = view(xy, depth, near + far, 8)
    assert set(face_map.unique().tolist()) == {0, 1}
    assert torch.allclose(weights.sum(dim=-1), torch.ones(8, 8))


def test_depth_is_compared_pixel_by_pixel_where_two_triangles_cross():
    # A square that leans away to the right and one that leans away to the left cross in the
    # middle: each is in front on its own half.
    xy = SQUARE + SQUARE
    depth = [0.0, 1.0, 1.0, 0.0, 1.0, 0.0, 0.0, 1.0]
    faces = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7)]
    face_map, _ = view(xy, depth, faces, 8)
    assert bool((face_map[:, :4] <= 1).all())
    assert bool((face_map[:, 4:] >= 2).all())


def test_a_view_agrees_with_the_texture_rasteriser_on_what_is_covered():
    generator = random.Random(7)
    xy = [(generator.random(), generator.random()) for _ in range(30)]
    faces = [tuple(generator.sample(range(30), 3)) for _ in range(12)]
    depth = [generator.random() for _ in range(30)]
    face_map, weights = view(xy, depth, faces, 24, max_pairs=50)
    flat, _ = run(xy, faces, 24)
    assert ((face_map >= 0) == (flat >= 0)).all()
    # Every drawn pixel is at least as near as any other triangle that covers its centre.
    corner_depth = torch.tensor(depth)[torch.tensor(faces)]
    drawn = (weights * corner_depth[face_map.clamp(min=0)]).sum(dim=-1)
    for index in range(len(faces)):
        alone, alone_weights = view(xy, depth, [faces[index]], 24)
        there = alone >= 0
        other = (alone_weights * corner_depth[index]).sum(dim=-1)
        assert bool((drawn[there] <= other[there] + 1e-5).all())


def test_a_view_of_nothing_is_empty():
    face_map, weights = view([(2, 2), (3, 2), (2, 3)], [1.0, 1.0, 1.0], [(0, 1, 2)], 4)
    assert bool((face_map == -1).all()) and bool((weights == 0).all())
