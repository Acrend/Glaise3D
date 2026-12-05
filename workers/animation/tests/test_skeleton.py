"""Unit tests for skeleton.py."""

import json
from pathlib import Path

import numpy as np
import pytest
from rigs import write_rig

from glaise_animation.skeleton import fix_annotation, joint_positions, limit_bones
from glaise_rig.finish import bone_count


def test_limit_bones_default_merges_four_from_seventy_two(tmp_path: Path) -> None:
    source = write_rig(tmp_path / "rig.glb", bones=72)
    target = tmp_path / "out.glb"
    info = limit_bones(source, target)
    assert info == {"bones_before": 72, "bones_after": 68, "merged": 4}
    assert bone_count(target) == 68


def test_limit_bones_under_limit_copies_unchanged(tmp_path: Path) -> None:
    source = write_rig(tmp_path / "rig.glb", bones=3)
    target = tmp_path / "out.glb"
    info = limit_bones(source, target)
    assert info == {"bones_before": 3, "bones_after": 3, "merged": 0}
    assert target.read_bytes() == source.read_bytes()


def test_limit_bones_custom_limit_of_five(tmp_path: Path) -> None:
    source = write_rig(tmp_path / "rig.glb", bones=12)
    target = tmp_path / "out.glb"
    limit_bones(source, target, max_bones=5)
    assert bone_count(target) == 5


def test_joint_positions_returns_named_positions_median_and_height(tmp_path: Path) -> None:
    rig = write_rig(tmp_path / "rig.glb")
    pos, cx, height = joint_positions(rig)
    assert "bone1" in pos
    assert pos["bone1"] == pytest.approx(np.array([0.0, 1.0 / 3.0, 0.0]), abs=1e-4)
    assert cx == pytest.approx(0.0, abs=1e-4)
    assert height == pytest.approx(1.0, abs=1e-4)


def test_fix_annotation_keeps_symmetric_labels(tmp_path: Path) -> None:
    rig = write_rig(tmp_path / "rig.glb")
    ann_path = tmp_path / "ann.json"
    annotation = {
        "joints": [
            {"raw": "bone0", "label": "Hips"},
            {"raw": "bone1", "label": "Bone"},
            {"raw": "bone2", "label": "Head"},
        ]
    }
    ann_path.write_text(json.dumps(annotation))
    info = fix_annotation(ann_path, rig)
    assert info["sides_fixed"] == 0
    assert info["pair"] == "kept"
    assert info["right"] is None
    assert info["left"] is None
    assert info["labelled"] == pytest.approx(0.67, abs=0.01)
    result = json.loads(ann_path.read_text())
    assert len(result["joints"]) == 3
    labels = [j["label"] for j in result["joints"]]
    assert labels == ["Hips", "Bone", "Head"]


def test_fix_annotation_leaves_unknown_joint_as_is(tmp_path: Path) -> None:
    rig = write_rig(tmp_path / "rig.glb")
    ann_path = tmp_path / "ann.json"
    annotation = {
        "joints": [
            {"raw": "ghost", "label": "Left Arm"},
        ]
    }
    ann_path.write_text(json.dumps(annotation))
    fix_annotation(ann_path, rig)
    result = json.loads(ann_path.read_text())
    assert result["joints"][0]["label"] == "Left Arm"
