"""Contract of the commands built by glaise_animation.unimate."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from glaise_animation.unimate import (
    CHARACTER,
    CODE_ENTRIES,
    TOOL_PYTHON,
    bake_command,
    fbx_command,
    prepare_command,
    run,
    run_folder,
    sample_command,
)
from glaise_animation.weights import Weights
from glaise_worker.child import ChildFailed


def test_run_folder_links_the_code_and_the_text_encoder(tmp_path):
    code = tmp_path / "code"
    code.mkdir()
    for entry in CODE_ENTRIES:
        (code / entry).mkdir()
    encoder = tmp_path / "t5"
    encoder.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    folder = run_folder(work, Weights(tmp_path / "run", encoder), code)
    assert folder == work / "unimate"
    for entry in CODE_ENTRIES:
        link = folder / entry
        assert link.is_symlink()
        assert link.resolve() == (code / entry).resolve()
    # The name UniMate asks the Hub for is a folder here: nothing is looked up.
    assert (folder / "google" / "flan-t5-base").resolve() == encoder.resolve()


def test_prepare_command_without_annotation_ends_with_annotate_rule(tmp_path):
    rig = tmp_path / "rig.glb"
    asset = tmp_path / "asset"
    run_dir = tmp_path / "run"
    cmd = prepare_command(rig, asset, run_dir, None, python=Path("/usr/bin/python3"))
    assert cmd[:4] == ["/usr/bin/python3", "-m", "data_process.rig_preprocess", "run"]
    assert "--input" in cmd
    assert cmd[cmd.index("--input") + 1] == str(rig)
    assert "--output_dir" in cmd
    assert cmd[cmd.index("--output_dir") + 1] == str(asset)
    assert "--name" in cmd
    assert cmd[cmd.index("--name") + 1] == CHARACTER
    assert "--exp_dir" in cmd
    assert cmd[cmd.index("--exp_dir") + 1] == str(run_dir)
    assert cmd[-4:] == ["--annotate", "rule", "--review", "--no_preview"]


def test_prepare_command_with_annotation_has_no_annotate_flag(tmp_path):
    rig = tmp_path / "rig.glb"
    asset = tmp_path / "asset"
    run_dir = tmp_path / "run"
    annotation = tmp_path / "annotation.json"
    cmd = prepare_command(rig, asset, run_dir, annotation, python=Path("/usr/bin/python3"))
    assert cmd[-2:] == ["--annotation", str(annotation)]
    assert "--annotate" not in cmd


def test_sample_command_contains_prompt_tries_seed_and_output(tmp_path):
    run_dir = tmp_path / "run"
    asset = tmp_path / "asset"
    samples = tmp_path / "samples"
    cmd = sample_command(run_dir, asset, "walks", 3, 7, samples, python=Path("/usr/bin/python3"))
    assert cmd[:3] == ["/usr/bin/python3", "-m", "unimate.inference.sample"]
    assert "--prompt" in cmd
    assert cmd[cmd.index("--prompt") + 1] == "walks"
    assert "--num_repetitions" in cmd
    assert cmd[cmd.index("--num_repetitions") + 1] == "3"
    assert "--seed" in cmd
    assert cmd[cmd.index("--seed") + 1] == "7"
    assert "--output_dir" in cmd
    assert cmd[cmd.index("--output_dir") + 1] == str(samples)
    assert "--only_save_motion" in cmd
    assert "--cfg_scale" not in cmd


def test_sample_command_with_guidance_ends_with_cfg_scale(tmp_path):
    run_dir = tmp_path / "run"
    asset = tmp_path / "asset"
    samples = tmp_path / "samples"
    cmd = sample_command(
        run_dir, asset, "walks", 3, 7, samples, guidance=9.0, python=Path("/usr/bin/python3")
    )
    assert cmd[-2:] == ["--cfg_scale", "9.0"]


def test_bake_command_is_bash_script_with_samples_and_animated(tmp_path):
    samples = tmp_path / "samples"
    animated = tmp_path / "animated"
    cmd = bake_command(samples, animated)
    assert cmd == ["bash", "scripts/run_animate_motion.sh", str(samples), str(animated)]


def test_fbx_command_starts_with_python_and_ends_with_source_target(tmp_path):
    source = tmp_path / "source.glb"
    target = tmp_path / "target.fbx"
    cmd = fbx_command(source, target, python=Path("/usr/bin/python3"))
    assert cmd[0] == "/usr/bin/python3"
    script = Path(cmd[1])
    assert script.name == "glb_to_fbx.py"
    assert script.exists()
    assert cmd[-2:] == [str(source), str(target)]


def test_run_sets_path_and_hf_hub_offline(tmp_path):
    lines: list[str] = []
    code = "import os;print(os.environ['PATH'].split(':')[0]);print(os.environ['HF_HUB_OFFLINE'])"
    run([sys.executable, "-c", code], tmp_path, lambda: None, on_line=lines.append)
    assert lines[0] == str(TOOL_PYTHON.parent)
    assert lines[1] == "1"


@pytest.mark.parametrize("path", [None, ""])
def test_run_without_a_path_keeps_the_current_folder_off_it(tmp_path, monkeypatch, path):
    # An empty entry of PATH is the current folder: the tool, which calls `python` and `blender`
    # by name, would then run a file of that name left in its run folder.
    if path is None:
        monkeypatch.delenv("PATH", raising=False)
    else:
        monkeypatch.setenv("PATH", path)
    lines: list[str] = []
    code = "import os;print(os.environ['PATH'])"
    run([sys.executable, "-c", code], tmp_path, lambda: None, on_line=lines.append)
    assert lines[0] == f"{TOOL_PYTHON.parent}{os.pathsep}{os.defpath}"


def test_child_that_ends_with_code_3_raises_child_failed(tmp_path):
    code = "import sys;sys.exit(3)"
    with pytest.raises(ChildFailed, match=r"^UniMate ended with code 3"):
        run([sys.executable, "-c", code], tmp_path, lambda: None)
