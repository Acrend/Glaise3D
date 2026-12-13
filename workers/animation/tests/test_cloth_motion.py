"""Fitted garments retain solver motion between anchors on both backends."""

import numpy as np
import pytest

from glaise_animation.tools.cloth_motion import fitted_positions, motion_guides


def test_folds_follow_the_solver_in_the_moving_frame():
    skin = np.array([[1.0, 0.0, 2.0]] * 3)
    simulated = skin + np.array([[0, 0, 0], [0, -0.006, 0], [0.012, 0, 0.016]])
    np.testing.assert_allclose(fitted_positions(simulated, skin), simulated)


def test_large_excursions_are_bounded_without_reversing_motion():
    skin = np.zeros((4, 3))
    simulated = np.array([0.025, 0.026, 0.05, 0.5])[:, None] * [0.6, -0.8, 0]
    result = fitted_positions(simulated, skin)
    lengths = np.linalg.norm(result, axis=1)
    np.testing.assert_allclose(lengths[:2], [0.025, 0.026], atol=1e-6)
    assert np.all(np.diff(lengths) > 0)
    assert lengths[-1] <= 0.055001
    np.testing.assert_allclose(result, lengths[:, None] * [0.6, -0.8, 0])


@pytest.mark.parametrize("base", ["shirt", "coat", "dress"])
def test_free_bodice_with_old_soft_pins_and_guided_sleeves(base):
    skin = np.array([[1, 0], [0.65, 0.35], [0.1, 0.9], [0, 1]])
    pins = np.array([0.32, 0, 0.32, 1])
    guided = motion_guides(base, skin, ["spine", "arm"], {"arm"}, pins)
    np.testing.assert_array_equal(guided, [False, False, True, False])


@pytest.mark.parametrize("base", ["pants", "suit"])
def test_fitted_legs_keep_their_guides_except_at_hard_pins(base):
    skin = np.ones((3, 1))
    guided = motion_guides(base, skin, ["leg"], set(), np.array([0, 0.32, 1]))
    np.testing.assert_array_equal(guided, [True, True, False])
