"""Regression tests for the profiles used before clipping the Blender shell."""

from types import SimpleNamespace

import numpy as np
import pytest

from glaise_animation.pattern import parse_pattern
from glaise_animation.tools.cloth_cut import collar_roots, extra_room, neckline_field, spine_centre
from glaise_worker import InvalidParams


def test_sleeves_start_at_both_shoulders_despite_uneven_mesh_density():
    joints = [[0.0025, 0, z] for z in range(5)] + [[0.04, 0, 5]]
    centre = spine_centre(joints)
    assert centre == pytest.approx(0.0025)
    ends = {"a": 0.1586, "b": -0.1476}
    assert collar_roots({k: x - centre for k, x in ends.items()}, 1.537) == {"a", "b"}


def test_paired_collars_straddling_threshold_and_unpaired_branches():
    assert collar_roots({"a": 0.121, "b": -0.115}, 1) == {"a", "b"}
    assert not collar_roots({"a": 0.13, "b": -0.115}, 1)
    assert collar_roots({"a": 0.08, "b": -0.23}, 1) == {"a"}
    assert collar_roots({"a": 0.08}, 1) == {"a"}


@pytest.mark.parametrize("style", [None, "v", "boat", "crew", "slit"])
def test_nape_stays_high_and_shoulders_connected(style):
    neck = np.array([0.1, 0.04, 1.3])
    for height in (1.3, 1.9):
        points = neck + height * np.array([[0, 0.04, 0], [0, -0.04, 0], [0.09, 0, 0]])
        back, front, shoulder = neckline_field(points, neck, height, style)
        assert back > 0 and front < 0 and shoulder > 0


def test_v_opens_only_at_centre_front():
    points = np.array([[0, -0.05, -0.06], [0.03, -0.05, -0.06]])
    assert (neckline_field(points, np.zeros(3), 1, "v") < 0).tolist() == [True, False]
    assert (neckline_field(points, np.zeros(3), 1, "crew") > 0).all()


def test_flare_starts_at_knee():
    anatomy = SimpleNamespace(hip_z=0.9, knee_z=0.5, height=1.6)
    z = np.array([0.7, 0.5, 0.3, 0.1])
    room = extra_room({"base": "pants", "legShape": "flare"}, anatomy, z < 0, z, 0, z, 0.1)
    assert room[0] == room[1] == 0 < room[2] < room[3]


def test_unknown_cut_is_rejected():
    with pytest.raises(InvalidParams):
        parse_pattern('{"version":1,"base":"shirt","neckline":"unknown"}')
