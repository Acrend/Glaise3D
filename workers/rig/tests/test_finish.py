"""Choosing and smoothing a rig: the rules of `finish`, with fakes for measuring."""

from __future__ import annotations

from pathlib import Path

from conftest import write_rig

from glaise_rig.finish import (
    Measured,
    best_of,
    bone_count,
    measured,
    smoothed,
    smoothing_passes,
)


def test_smoothing_passes_gives_three_strengths_scaled_by_the_mesh_size():
    assert smoothing_passes(25_000) == [4, 2, 1]
    assert smoothing_passes(1_000) == [2, 1]
    assert smoothing_passes(1_000_000) == [24, 12, 6]


def test_best_of_keeps_the_lowest_score_and_never_an_unmeasured_one():
    low = Measured(Path("a.glb"), {"score": 3.0})
    high = Measured(Path("b.glb"), {"score": 9.0})
    unmeasured = Measured(Path("c.glb"), None)
    assert best_of([high, low]) is low
    assert best_of([unmeasured, high]) is high
    assert best_of([unmeasured, Measured(Path("d.glb"), None)]) is unmeasured


def test_measured_returns_none_when_measuring_fails_instead_of_raising(tmp_path):
    def boom(_path: Path) -> dict[str, object]:
        raise ValueError("no mesh")

    result = measured(tmp_path / "raw.glb", measure=boom)
    assert result.measures is None
    assert result.score is None


def test_measured_takes_the_score_of_the_dictionary_it_got(tmp_path):
    result = measured(tmp_path / "raw.glb", measure=lambda _p: {"score": 2.5})
    assert result.score == 2.5


def test_smoothed_keeps_a_candidate_that_is_better_without_losing_follow(tmp_path):
    raw = Measured(tmp_path / "raw.glb", {"score": 5.0, "follow": 0.9, "vertices": 1_000})
    calls: list[int] = []

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        calls.append(iterations)
        target.write_bytes(b"")

    def measure(path: Path) -> dict[str, object]:
        passes = int(path.stem.removeprefix("raw.smooth"))
        return {"score": 4.0 if passes == 2 else 6.0, "follow": 0.9, "vertices": 1_000}

    kept, passes = smoothed(raw, tmp_path, smooth=smooth, measure=measure)
    assert passes == 2
    assert kept.path.name == "raw.smooth2.glb"
    assert kept.score == 4.0
    assert calls == [2, 1]


def test_smoothed_refuses_a_candidate_that_loses_too_much_follow(tmp_path):
    raw = Measured(tmp_path / "raw.glb", {"score": 5.0, "follow": 0.9, "vertices": 1_000})

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        target.write_bytes(b"")

    def measure(_path: Path) -> dict[str, object]:
        return {"score": 1.0, "follow": 0.8, "vertices": 1_000}

    kept, passes = smoothed(raw, tmp_path, smooth=smooth, measure=measure)
    assert kept is raw
    assert passes == 0


def test_smoothed_keeps_a_lower_score_when_nothing_can_lose_follow(tmp_path):
    raw = Measured(tmp_path / "raw.glb", {"score": 5.0, "follow": None, "vertices": 1_000})

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        target.write_bytes(b"")

    def measure(_path: Path) -> dict[str, object]:
        return {"score": 4.0, "follow": None, "vertices": 1_000}

    kept, passes = smoothed(raw, tmp_path, smooth=smooth, measure=measure)
    assert passes != 0
    assert kept.score == 4.0


def test_smoothed_returns_the_raw_rig_when_no_candidate_is_better(tmp_path):
    raw = Measured(tmp_path / "raw.glb", {"score": 1.0, "follow": 0.9, "vertices": 1_000})

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        target.write_bytes(b"")

    def measure(_path: Path) -> dict[str, object]:
        return {"score": 9.0, "follow": 0.9, "vertices": 1_000}

    kept, passes = smoothed(raw, tmp_path, smooth=smooth, measure=measure)
    assert kept is raw
    assert passes == 0


def test_smoothed_returns_an_unmeasured_raw_rig_as_it_is(tmp_path):
    raw = Measured(tmp_path / "raw.glb", None)
    calls: list[int] = []

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        calls.append(iterations)
        target.write_bytes(b"")

    kept, passes = smoothed(raw, tmp_path, smooth=smooth, measure=lambda _p: {})
    assert kept is raw
    assert passes == 0
    assert calls == []


def test_smoothed_keeps_the_raw_rig_when_the_retouch_itself_fails(tmp_path):
    raw = Measured(tmp_path / "raw.glb", {"score": 5.0, "follow": 0.9, "vertices": 1_000})

    def smooth(_source: Path, _target: Path, iterations: int) -> None:
        raise ValueError("a file this code cannot rewrite")

    kept, passes = smoothed(raw, tmp_path, smooth=smooth, measure=lambda _p: {"score": 0.0})
    assert kept is raw
    assert passes == 0


def test_smoothed_with_the_real_functions_does_not_make_the_score_worse(tmp_path):
    raw = measured(write_rig(tmp_path / "raw.glb", leak=0.3))
    kept, _passes = smoothed(raw, tmp_path)
    assert kept.path.exists()
    assert kept.score is not None
    assert kept.score <= raw.score


def test_bone_count_reads_the_skeleton_and_gives_zero_for_a_file_without_one(tmp_path):
    assert bone_count(write_rig(tmp_path / "five.glb", bones=5)) == 5
    (tmp_path / "broken.glb").write_bytes(b"not a model")
    assert bone_count(tmp_path / "broken.glb") == 0
