"""Unit tests for measures.py."""

import math
from pathlib import Path

import pytest
from rigs import write_rig

from glaise_animation.measures import AnimatedGlb, clip_score, measure_clip, says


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


# ─── The words of the sentence ──────────────────────────────────────────────────────────────────

# A clip with nothing to blame: upright, moving, on the ground. Each test changes one measure.
CLEAN = {
    "torn": 0.0,
    "stretch_p99": 1.0,
    "slide": 0.0,
    "ground_min": 0.0,
    "ground_mean": 0.0,
    "jerk": 0.0,
    "amplitude": 0.3,
    "tilt": 0.0,
    "travel": 0.5,
    "heading": None,
}


def cost(prompt: str, **measure: float) -> float:
    """What one changed measure adds to the score of a clean clip, for this sentence."""
    return round(clip_score({**CLEAN, **measure}, prompt) - clip_score(CLEAN, prompt), 2)


@pytest.mark.parametrize(
    ("text", "word", "expected"),
    [
        ("a knight walks forward", "walk", True),
        ("Running, then a jump.", "run", True),
        ("a soldier walks", "die", False),
        ("grunts", "run", False),
        ("stands still", ("idle", "still"), True),
        ("does a handstand", ("idle", "stand"), False),
        ("a straightforward dance", "forward", False),
        ("", "walk", False),
    ],
)
def test_says_reads_the_sentence_word_by_word(text, word, expected) -> None:
    assert says(text, word) is expected


@pytest.mark.parametrize(
    "prompt",
    [
        "a soldier walks forward",  # "die" is in "soldier"
        "bends an elbow",  # "bow" is in "elbow"
        "a bird flies forward",  # "lie" is in "flies"
        "walks forward to the waterfall",  # "fall" is in "waterfall"
        "a knight walks forward",
    ],
)
def test_a_body_that_ends_lying_down_costs_when_no_word_asks_for_it(prompt) -> None:
    assert cost(prompt, tilt=85.0) == 32.0


@pytest.mark.parametrize(
    "prompt",
    [
        "falls forward",
        "is falling",
        "rolls on the ground",
        "does a backflip",
        "does a frontflip",
        "does a sideflip",
        "flips",
        "lies down",
        "sleeps",
        "is asleep on the floor",
        "freefalls",
        "dies",
        "crawls",
        "takes a bow",
    ],
)
def test_a_body_that_ends_lying_down_costs_nothing_when_a_word_asks_for_it(prompt) -> None:
    assert cost(prompt, tilt=85.0) == 0.0


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("jumps", 35.0),
        ("does a handstand", 35.0),  # "stand" is in "handstand"
        ("stands still", 0.0),
        ("is standing", 0.0),
        ("waves", 0.0),
        ("looks around", 0.0),
        ("breathes", 0.0),
        ("nods", 0.0),
        ("idle", 0.0),
    ],
)
def test_a_frozen_clip_costs_unless_a_word_asks_for_stillness(prompt, expected) -> None:
    assert cost(prompt, amplitude=0.01) == expected


def test_a_walk_is_not_asked_to_cover_the_ground_of_a_run_because_of_grunts() -> None:
    # 0.45 of the height is enough for a walk (0.4) and too little for a run (0.8).
    assert cost("walks forward", travel=0.45) == 0.0
    assert cost("walks forward and grunts", travel=0.45) == 0.0  # "run" is in "grunts"
    assert cost("runs forward", travel=0.45) > 0.0
    assert cost("is running forward", travel=0.45) > 0.0


def test_a_fall_forward_is_not_asked_to_cover_ground_and_a_waterfall_changes_nothing() -> None:
    assert cost("falls forward", travel=0.0) == 0.0
    assert cost("freefalls forward", travel=0.0) == 0.0
    assert cost("walks forward to the waterfall", travel=0.0) == cost("walks forward", travel=0.0)
    assert cost("walks forward", travel=0.0) > 0.0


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
