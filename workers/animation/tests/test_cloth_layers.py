"""Regression cases for layered rest poses, without Blender or a GPU."""

from types import SimpleNamespace

import numpy as np
import pytest

from glaise_animation.tools.cloth_layers import fit, release_fold

SKIRT = np.array([[-0.2, -0.2, 0.6], [0.2, 0.2, 1.0]])


def panel(normal):
    def ray_cast(origin, direction, distance):
        travel = (0.18 - origin[1]) / direction[1]
        point = origin + direction * travel
        if not 0 <= travel <= distance or not 0.6 <= point[2] <= 1:
            return None, None, None, None
        return point, normal, 0, travel

    return SimpleNamespace(ray_cast=ray_cast)


@pytest.mark.parametrize("sign", [-1, 1])
def test_deep_crossing_clears_a_sloped_fold_with_either_winding(sign):
    normal = np.array([0, 0.6, 0.8]) * sign
    cape = np.array([[0, 0.09, 0.8], [0, 0.22, 0.8]])
    result = fit(cape, [], SKIRT, panel(normal), None, True, 0.006)
    assert abs(np.dot(result[0] - [0, 0.18, 0.8], normal)) == pytest.approx(0.006)
    np.testing.assert_array_equal(result[1], cape[1])


def test_support_continues_across_the_hem_but_not_onto_another_panel():
    cape = np.array([[0, 0.12, 0.59], [0, 0.12, 0.55], [0, 0.12, 0.55]])
    result = fit(cape, [(0, 1)], SKIRT, panel([0, 1, 0]), None, True, 0.006)
    assert result[0, 1] == pytest.approx(0.186)
    assert 0.12 < result[1, 1] < result[0, 1]
    np.testing.assert_array_equal(result[2], cape[2])


def test_body_blocks_a_panel_on_the_far_side_of_an_arm():
    body = SimpleNamespace(
        find_nearest=lambda p: ([0, 0.1, p[2]], [0, 1, 0], 0, 0.02),
        ray_cast=lambda *args: ([0, 0.15, 0.8], None, 0, 0.03),
    )
    cape = np.array([[0, 0.12, 0.8]])
    result = fit(cape, [], SKIRT, panel([0, 1, 0]), body, False, 0.006)
    np.testing.assert_array_equal(result, cape)


def test_upturned_hem_recovers_without_dragging_a_nearby_sleeve():
    cut = np.array([[0, 0, 0.8], [0, 0, 0.83], [0.01, 0, 0.82]])
    draped = cut.copy()
    draped[:, 2] += [0.15, 0.015, -0.02]
    # The last edge joins an added panel beyond the fitted part.
    fixed = release_fold(cut, draped, [(0, 1), (1, 3)])
    np.testing.assert_allclose(fixed[:, 2], [0.8, 0.835, 0.8])
    np.testing.assert_array_equal(release_fold(cut, fixed, [(0, 1)]), fixed)


def test_normal_folds_are_preserved():
    cut = np.array([[0, 0, 0.8], [0, 0, 0.83]])
    draped = cut.copy()
    draped[:, 2] += [0.012, -0.04]
    np.testing.assert_array_equal(release_fold(cut, draped, [(0, 1)]), draped)
