"""Contract of the clip rules: finished, best_of, is_stuck, Clip, constants."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from rigs import write_rig

from glaise_animation.clips import (
    SMOOTHING_FRAMES,
    UNMEASURED,
    Clip,
    best_of,
    finished,
    is_stuck,
)
from glaise_animation.measures import clip_score


def measures_with(
    duration_s=1.0,
    bones=3,
    stretch_p99=1.0,
    stretch_worst=1.0,
    torn=0.0,
    ground_min=0.0,
    ground_mean=0.0,
    slide=0.5,
    amplitude=0.3,
    jerk=0.0,
    path=0.0,
    travel=0.0,
    heading=None,
    loop_gap=0.0,
    tilt=0.0,
) -> dict[str, Any]:
    return {
        "duration_s": duration_s,
        "bones": bones,
        "stretch_p99": stretch_p99,
        "stretch_worst": stretch_worst,
        "torn": torn,
        "ground_min": ground_min,
        "ground_mean": ground_mean,
        "slide": slide,
        "amplitude": amplitude,
        "jerk": jerk,
        "path": path,
        "travel": travel,
        "heading": heading,
        "loop_gap": loop_gap,
        "tilt": tilt,
    }


def test_finished_on_a_real_clip_returns_a_clip_with_measures_and_smoothing(tmp_path):
    path = write_rig(tmp_path / "clip.glb", sway=0.6)
    clip = finished(path, "waves", loop=False)
    assert clip.path == path
    assert isinstance(clip.measures, dict)
    assert clip.score == clip_score(clip.measures, "waves")
    assert clip.retouches.get("smoothing") == 0.8
    files = list(path.parent.iterdir())
    assert len(files) == 1
    assert files[0].name == "clip.glb"


def test_finished_with_a_raising_retouch_still_measures_and_keeps_the_file(tmp_path):
    path = write_rig(tmp_path / "clip.glb", sway=0.6)
    original_bytes = path.read_bytes()

    def bad_retouch(source, target, **options):
        raise RuntimeError("no retouch")

    clip = finished(path, "waves", loop=False, retouch=bad_retouch)
    assert clip.retouches == {}
    assert path.read_bytes() == original_bytes


def test_finished_with_a_raising_measure_returns_unmeasured_clip(tmp_path):
    path = write_rig(tmp_path / "clip.glb", sway=0.6)

    def bad_measure(p):
        raise RuntimeError("no measure")

    clip = finished(path, "waves", loop=False, measure=bad_measure)
    assert clip.measures is None
    assert clip.score == UNMEASURED


def test_the_first_retouch_receives_ground_loop_and_smooth(tmp_path):
    path = write_rig(tmp_path / "clip.glb", sway=0.6)
    recorded: dict[str, Any] = {}

    def fake_retouch(source, target, **options):
        recorded.update(options)
        shutil.copyfile(source, target)
        return {"frames": 31}

    def fake_measure(p):
        return measures_with()

    finished(path, "waves", loop=True, retouch=fake_retouch, measure=fake_measure)
    assert recorded["ground"] is True
    assert recorded["loop"] is True
    assert recorded["smooth"] == SMOOTHING_FRAMES


def test_feet_retouch_is_kept_only_when_it_lowers_the_score_enough(tmp_path):
    path = write_rig(tmp_path / "clip.glb", sway=0.6)

    def fake_retouch(source, target, **options):
        shutil.copyfile(source, target)
        if options.get("feet") and not options.get("ik"):
            return {"feet": {"bones": 2}}
        if options.get("feet") and options.get("ik"):
            return {"feet": {"bones": 2}, "ik": {"limbs": 2}}
        return {}

    def fake_measure(p):
        name = p.name
        if ".feet." in name:
            return measures_with(slide=0.1)
        if ".ik." in name:
            return measures_with(slide=0.095)
        return measures_with(slide=0.5)

    clip = finished(path, "waves", loop=False, retouch=fake_retouch, measure=fake_measure)
    assert clip.score == 6.0
    assert "feet" in clip.retouches
    assert "ik" not in clip.retouches


def test_feet_retouch_not_enough_gain_is_discarded(tmp_path):
    path = write_rig(tmp_path / "clip.glb", sway=0.6)

    def fake_retouch(source, target, **options):
        shutil.copyfile(source, target)
        if options.get("feet") and not options.get("ik"):
            return {"feet": {"bones": 2}}
        if options.get("feet") and options.get("ik"):
            return {"feet": {"bones": 2}, "ik": {"limbs": 2}}
        return {}

    def fake_measure(p):
        name = p.name
        if ".feet." in name:
            return measures_with(slide=0.49)
        if ".ik." in name:
            return measures_with(slide=0.49)
        return measures_with(slide=0.5)

    clip = finished(path, "waves", loop=False, retouch=fake_retouch, measure=fake_measure)
    assert clip.score == 30.0
    assert "feet" not in clip.retouches
    assert "ik" not in clip.retouches


def test_best_of_returns_the_clip_with_the_lowest_score():
    good = Clip(Path("good.glb"), measures_with(slide=0.1), 6.0)
    bad = Clip(Path("bad.glb"), measures_with(slide=0.5), 30.0)
    assert best_of([bad, good]) is good


def test_best_of_puts_an_unmeasured_clip_last():
    measured = Clip(Path("ok.glb"), measures_with(), 30.0)
    unmeasured = Clip(Path("none.glb"), None, UNMEASURED)
    assert best_of([unmeasured, measured]) is measured


@pytest.mark.parametrize(
    ("prompt", "travel", "amplitude", "expected"),
    [
        ("walks forward", 0.2, 0.3, True),
        ("walks forward", 0.35, 0.3, False),
        ("runs forward", 0.5, 0.3, True),
        ("runs forward", 0.7, 0.3, False),
        ("falls forward", 0.0, 0.3, False),
        ("dances", 0.0, 0.05, True),
        ("stands idle", 0.0, 0.05, False),
        ("dances", 0.0, 0.1, False),
        # The sentence is read word by word: "grunts" is not a run, a "waterfall" is not a fall,
        # a "handstand" is not standing.
        ("walks forward and grunts", 0.45, 0.3, False),
        ("is running forward", 0.45, 0.3, True),
        ("walks forward to the waterfall", 0.2, 0.3, True),
        ("freefalls forward", 0.0, 0.3, False),
        ("does a handstand", 0.0, 0.05, True),
        ("stands still", 0.0, 0.05, False),
        ("Looks around.", 0.0, 0.05, False),
    ],
)
def test_is_stuck(prompt, travel, amplitude, expected):
    clip = Clip(Path("c.glb"), measures_with(travel=travel, amplitude=amplitude), 0.0)
    assert is_stuck(prompt, clip) is expected


def test_is_stuck_never_returns_true_for_a_clip_without_measures():
    clip = Clip(Path("c.glb"), None, UNMEASURED)
    assert is_stuck("dances", clip) is False
