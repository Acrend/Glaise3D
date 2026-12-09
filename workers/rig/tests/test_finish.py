"""Choosing and smoothing a rig: the rules of `finish`, with fakes for measuring."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from rigs import write_rig

from glaise_rig.finish import (
    Measured,
    best_of,
    bone_count,
    measured,
    smoothed,
    smoothing_passes,
)
from glaise_rig.measures import Glb, rig_score
from glaise_rig.smoothing import smooth_weights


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


def test_rig_score_takes_a_follow_of_zero_for_a_measure_not_for_an_absent_one():
    measures = {"reach_p95": 0.0, "unweighted": 0.0}
    assert rig_score({**measures, "follow": 0.0}) == 270.0
    assert rig_score({**measures, "follow": 0.01}) == 267.0
    assert rig_score(measures) == 0.0
    assert rig_score({**measures, "follow": None}) == 0.0


def test_smoothed_keeps_a_candidate_that_is_better_without_losing_follow(tmp_path):
    raw = Measured(tmp_path / "raw.glb", {"score": 5.0, "follow": 0.9, "vertices": 1_000})
    calls: list[int] = []

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        calls.append(iterations)
        target.write_bytes(b"")

    def measure(path: Path) -> dict[str, object]:
        passes = int(path.stem.removeprefix("raw.smooth"))
        return {"score": 4.0 if passes == 2 else 6.0, "follow": 0.9, "vertices": 1_000}

    kept, passes = smoothed(raw, smooth=smooth, measure=measure)
    assert passes == 2
    assert kept.path.name == "raw.smooth2.glb"
    assert kept.score == 4.0
    assert calls == [2, 1]


def test_smoothed_keeps_a_better_candidate_of_a_rig_whose_follow_was_zero(tmp_path):
    raw = Measured(tmp_path / "raw.glb", {"score": 5.0, "follow": 0.0, "vertices": 1_000})

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        target.write_bytes(b"")

    def measure(_path: Path) -> dict[str, object]:
        return {"score": 1.0, "follow": 0.01, "vertices": 1_000}

    kept, passes = smoothed(raw, smooth=smooth, measure=measure)
    assert kept.measures["follow"] == 0.01
    assert passes > 0


@pytest.mark.parametrize("follow", [0.8, 0.0])
def test_smoothed_refuses_a_candidate_that_loses_too_much_follow(tmp_path, follow):
    raw = Measured(tmp_path / "raw.glb", {"score": 5.0, "follow": 0.9, "vertices": 1_000})

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        target.write_bytes(b"")

    def measure(_path: Path) -> dict[str, object]:
        return {"score": 1.0, "follow": follow, "vertices": 1_000}

    kept, passes = smoothed(raw, smooth=smooth, measure=measure)
    assert kept is raw
    assert passes == 0


def test_smoothed_keeps_a_lower_score_when_nothing_can_lose_follow(tmp_path):
    raw = Measured(tmp_path / "raw.glb", {"score": 5.0, "follow": None, "vertices": 1_000})

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        target.write_bytes(b"")

    def measure(_path: Path) -> dict[str, object]:
        return {"score": 4.0, "follow": None, "vertices": 1_000}

    kept, passes = smoothed(raw, smooth=smooth, measure=measure)
    assert passes != 0
    assert kept.score == 4.0


def test_smoothed_returns_the_raw_rig_when_no_candidate_is_better(tmp_path):
    raw = Measured(tmp_path / "raw.glb", {"score": 1.0, "follow": 0.9, "vertices": 1_000})

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        target.write_bytes(b"")

    def measure(_path: Path) -> dict[str, object]:
        return {"score": 9.0, "follow": 0.9, "vertices": 1_000}

    kept, passes = smoothed(raw, smooth=smooth, measure=measure)
    assert kept is raw
    assert passes == 0


def test_smoothed_returns_an_unmeasured_raw_rig_as_it_is(tmp_path):
    raw = Measured(tmp_path / "raw.glb", None)
    calls: list[int] = []

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        calls.append(iterations)
        target.write_bytes(b"")

    kept, passes = smoothed(raw, smooth=smooth, measure=lambda _p: {})
    assert kept is raw
    assert passes == 0
    assert calls == []


def test_smoothed_keeps_the_raw_rig_when_the_retouch_itself_fails(tmp_path):
    raw = Measured(tmp_path / "raw.glb", {"score": 5.0, "follow": 0.9, "vertices": 1_000})

    def smooth(_source: Path, _target: Path, iterations: int) -> None:
        raise ValueError("a file this code cannot rewrite")

    kept, passes = smoothed(raw, smooth=smooth, measure=lambda _p: {"score": 0.0})
    assert kept is raw
    assert passes == 0


def files_in(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def test_smoothed_leaves_only_the_raw_rig_and_the_candidate_it_keeps(tmp_path):
    # The work folder is in memory in the image: a candidate that is not kept must not stay.
    raw = Measured(tmp_path / "raw.glb", {"score": 5.0, "follow": 0.9, "vertices": 25_000})
    raw.path.write_bytes(b"raw")
    scores = {4: 4.0, 2: 3.0, 1: 6.0}

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        target.write_bytes(b"smoothed")

    def measure(path: Path) -> dict[str, object]:
        passes = int(path.stem.removeprefix("raw.smooth"))
        return {"score": scores[passes], "follow": 0.9, "vertices": 25_000}

    kept, passes = smoothed(raw, smooth=smooth, measure=measure)
    # Four passes were kept first, then replaced by two; one pass was worse than both.
    assert passes == 2
    assert kept.path.name == "raw.smooth2.glb"
    assert files_in(tmp_path) == ["raw.glb", "raw.smooth2.glb"]


@pytest.mark.parametrize(("score", "follow"), [(9.0, 0.9), (1.0, 0.5)])
def test_smoothed_leaves_only_the_raw_rig_when_it_keeps_no_candidate(tmp_path, score, follow):
    raw = Measured(tmp_path / "raw.glb", {"score": 5.0, "follow": 0.9, "vertices": 25_000})
    raw.path.write_bytes(b"raw")

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        target.write_bytes(b"smoothed")

    def measure(_path: Path) -> dict[str, object]:
        return {"score": score, "follow": follow, "vertices": 25_000}

    kept, _passes = smoothed(raw, smooth=smooth, measure=measure)
    assert kept is raw
    assert files_in(tmp_path) == ["raw.glb"]


@pytest.mark.parametrize("fails", ["smoothing", "measuring"])
def test_smoothed_deletes_what_a_failed_retouch_wrote(tmp_path, fails):
    raw = Measured(tmp_path / "raw.glb", {"score": 5.0, "follow": 0.9, "vertices": 25_000})
    raw.path.write_bytes(b"raw")

    def smooth(_source: Path, target: Path, iterations: int) -> None:
        target.write_bytes(b"half a file")
        if fails == "smoothing":
            raise ValueError("stopped while writing")

    def measure(_path: Path) -> dict[str, object]:
        raise ValueError("a file this code cannot read")

    kept, _passes = smoothed(raw, smooth=smooth, measure=measure)
    assert kept is raw
    assert files_in(tmp_path) == ["raw.glb"]


def test_smoothed_with_the_real_functions_does_not_make_the_score_worse(tmp_path):
    raw = measured(write_rig(tmp_path / "raw.glb", leak=0.3))
    kept, _passes = smoothed(raw)
    assert kept.path.exists()
    assert kept.score is not None
    assert kept.score <= raw.score


def test_smoothing_a_skeleton_of_fewer_than_four_bones_keeps_each_vertex_its_own_weights(tmp_path):
    # Three bones give three influences per vertex, written into an accessor of four columns.
    raw = write_rig(tmp_path / "raw.glb", bones=3, leak=0.2)
    smooth_weights(raw, tmp_path / "smooth.glb", iterations=4)
    skin = Glb(tmp_path / "smooth.glb").skinned()
    joints, weights = skin["j"], skin["w"]
    assert np.allclose(weights.sum(axis=1), 1.0, atol=1e-3)
    for vertex_joints, vertex_weights in zip(joints, weights, strict=True):
        used = vertex_joints[vertex_weights > 0]
        assert len(set(used.tolist())) == len(used)
    # The fourth slot is padding: no joint, no weight.
    assert not joints[:, 3].any() and not weights[:, 3].any()
    # One vertex of the bottom ring, and the first rings of the second and third bones: each
    # vertex reads its own smoothed influences. The bottom one gains a small third influence.
    assert joints[0].tolist() == [0, 1, 2, 0]
    assert np.allclose(weights[0], [0.7991, 0.2007, 0.0002, 0.0], atol=1e-3)
    assert 0 < weights[0, 2] < 1e-3
    assert joints[16].tolist() == [1, 0, 2, 0]
    assert np.allclose(weights[16], [0.6045, 0.26, 0.1355, 0.0], atol=1e-3)
    assert joints[32].tolist() == [2, 1, 0, 0]
    assert np.allclose(weights[32], [0.6051, 0.2599, 0.135, 0.0], atol=1e-3)


def test_bone_count_reads_the_skeleton_and_gives_zero_for_a_file_without_one(tmp_path):
    assert bone_count(write_rig(tmp_path / "five.glb", bones=5)) == 5
    (tmp_path / "broken.glb").write_bytes(b"not a model")
    assert bone_count(tmp_path / "broken.glb") == 0
