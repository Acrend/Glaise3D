"""Unit tests for retouch.py."""

from pathlib import Path

import numpy as np
import pytest
from rigs import write_rig

from glaise_animation.retouch import retouch_clip
from glaise_rig.measures import Glb


def test_retouch_clip_raises_on_file_without_animation(tmp_path: Path) -> None:
    source = write_rig(tmp_path / "rig.glb")
    target = tmp_path / "out.glb"
    with pytest.raises(ValueError, match="contains no animation"):
        retouch_clip(source, target)


def test_retouch_clip_smooth_returns_expected_info(tmp_path: Path) -> None:
    source = write_rig(tmp_path / "rig.glb", sway=0.6)
    target = tmp_path / "out.glb"
    info = retouch_clip(source, target, smooth=0.8)
    assert info["frames"] == 31
    assert info["smoothing"] == 0.8
    assert info["duration_s"] == 1.0


def test_retouch_clip_target_can_be_measured(tmp_path: Path) -> None:
    from glaise_animation.measures import measure_clip

    source = write_rig(tmp_path / "rig.glb", sway=0.6)
    target = tmp_path / "out.glb"
    retouch_clip(source, target, smooth=0.8)
    m = measure_clip(target)
    assert "duration_s" in m
    assert m["duration_s"] == pytest.approx(1.0, abs=0.05)


def test_retouch_clip_source_bytes_unchanged(tmp_path: Path) -> None:
    source = write_rig(tmp_path / "rig.glb", sway=0.6)
    target = tmp_path / "out.glb"
    original = source.read_bytes()
    retouch_clip(source, target, smooth=0.8)
    assert source.read_bytes() == original


def test_retouch_clip_mesh_is_untouched(tmp_path: Path) -> None:
    source = write_rig(tmp_path / "rig.glb", sway=0.6)
    target = tmp_path / "out.glb"
    retouch_clip(source, target, smooth=0.8)
    src_v = Glb(source).skinned()["v"]
    tgt_v = Glb(target).skinned()["v"]
    assert np.array_equal(src_v, tgt_v)


def test_retouch_clip_feet_removes_slide(tmp_path: Path) -> None:
    from glaise_animation.measures import measure_clip

    source = write_rig(tmp_path / "rig.glb", sway=0.6, travel=1.0)
    target = tmp_path / "out.glb"
    info = retouch_clip(source, target, feet=True)
    assert "feet" in info
    m = measure_clip(target)
    assert m["slide"] == pytest.approx(0.0, abs=0.05)
    assert m["travel"] == pytest.approx(0.0, abs=0.05)


def test_retouch_clip_loop_returns_entry_with_required_keys(tmp_path: Path) -> None:
    from glaise_animation.measures import measure_clip

    source = write_rig(tmp_path / "rig.glb", sway=0.6)
    target = tmp_path / "out.glb"
    info = retouch_clip(source, target, loop=True)
    assert "loop" in info
    loop_info = info["loop"]
    assert "from" in loop_info
    assert "to" in loop_info
    assert "gap" in loop_info
    assert 0.8 <= info["duration_s"] <= 1.0
    m = measure_clip(target)
    assert m["duration_s"] == pytest.approx(info["duration_s"], abs=0.05)


def test_retouch_clip_ground_false_no_extra_keys(tmp_path: Path) -> None:
    source = write_rig(tmp_path / "rig.glb", sway=0.6)
    target = tmp_path / "out.glb"
    info = retouch_clip(source, target, ground=False)
    assert set(info.keys()) == {"frames", "duration_s"}
