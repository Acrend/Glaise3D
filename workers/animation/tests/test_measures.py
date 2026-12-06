"""Unit tests for measures.py."""

import math
from pathlib import Path

import pytest
from rigs import write_rig

from glaise_animation.measures import AnimatedGlb, clip_score, measure_clip


def test_measure_clip_raises_on_file_without_animation(tmp_path: Path) -> None:
    path = write_rig(tmp_path / "rig.glb")
    with pytest.raises(ValueError, match="contains no animation"):
        measure_clip(path)


def test_measure_clip_returns_expected_keys_and_values(tmp_path: Path) -> None:
    path = write_rig(tmp_path / "rig.glb", sway=0.6)
    m = measure_clip(path)
    assert list(m.keys()) == [
        "duration_s",
        "bones",
        "stretch_p99",
        "stretch_worst",
        "torn",
        "ground_min",
        "ground_mean",
        "slide",
        "amplitude",
        "jerk",
        "path",
        "travel",
        "heading",
        "loop_gap",
        "tilt",
    ]
    assert m["duration_s"] == 1.0
    assert m["bones"] == 3
    assert m["travel"] == 0.0
    assert m["tilt"] == 0.0
    assert m["heading"] is None
    assert 0.2 < m["amplitude"] < 0.4


def test_measure_clip_travel_and_heading(tmp_path: Path) -> None:
    path = write_rig(tmp_path / "rig.glb", sway=0.6, travel=1.0)
    m = measure_clip(path)
    assert m["travel"] == pytest.approx(1.0)
    assert m["path"] == pytest.approx(1.0, abs=0.1)
    assert m["heading"] == pytest.approx(0.0, abs=1.0)


def test_wider_movement_has_larger_amplitude(tmp_path: Path) -> None:
    narrow = measure_clip(write_rig(tmp_path / "narrow.glb", sway=0.3))
    wide = measure_clip(write_rig(tmp_path / "wide.glb", sway=1.2))
    assert wide["amplitude"] > narrow["amplitude"]


def test_clip_score_prefers_moving_over_frozen_for_dances(tmp_path: Path) -> None:
    frozen = measure_clip(write_rig(tmp_path / "frozen.glb", sway=0.02))
    moving = measure_clip(write_rig(tmp_path / "moving.glb", sway=0.6))
    assert clip_score(frozen, "dances") > clip_score(moving, "dances")


def test_clip_score_is_zero_for_stands_still(tmp_path: Path) -> None:
    frozen = measure_clip(write_rig(tmp_path / "rig.glb", sway=0.02))
    assert clip_score(frozen, "stands still") == 0.0


def test_clip_score_walks_forward_costs_about_60_more_than_waves(tmp_path: Path) -> None:
    m = measure_clip(write_rig(tmp_path / "rig.glb", sway=0.6))
    diff = clip_score(m, "walks forward") - clip_score(m, "waves")
    assert diff == pytest.approx(60.0, abs=5.0)


def test_clip_score_in_place_penalises_travel(tmp_path: Path) -> None:
    m = measure_clip(write_rig(tmp_path / "rig.glb", sway=0.6, travel=1.0))
    assert clip_score(m, "dances in place") > clip_score(m, "dances")


def test_animated_glb_clips_lists_one_clip_with_correct_metadata(tmp_path: Path) -> None:
    path = write_rig(tmp_path / "rig.glb", sway=0.6)
    glb = AnimatedGlb(path)
    clips = glb.clips()
    assert len(clips) == 1
    clip = clips[0]
    assert clip["name"] == "sway"
    assert clip["duration"] == pytest.approx(1.0)
    targets = [(ch[0], ch[1]) for ch in clip["channels"][:2]]
    assert targets == [(2, "rotation"), (1, "translation")]


def test_pose_at_mid_clip_gives_half_angle_rotation(tmp_path: Path) -> None:
    path = write_rig(tmp_path / "rig.glb", sway=0.6)
    glb = AnimatedGlb(path)
    clip = glb.clips()[0]
    pose = glb.pose_at(clip, 0.5)
    rot = pose[2][1]
    expected = [0.0, 0.0, math.sin(0.3), math.cos(0.3)]
    assert list(rot) == pytest.approx(expected, abs=1e-4)


def test_pose_at_start_gives_identity_rotation(tmp_path: Path) -> None:
    path = write_rig(tmp_path / "rig.glb", sway=0.6)
    glb = AnimatedGlb(path)
    clip = glb.clips()[0]
    pose = glb.pose_at(clip, 0.0)
    rot = pose[2][1]
    assert list(rot) == pytest.approx([0.0, 0.0, 0.0, 1.0], abs=1e-4)
