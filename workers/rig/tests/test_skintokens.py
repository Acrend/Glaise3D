"""The child process that runs SkinTokens: links, command lines, and running it."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from glaise_rig.skintokens import (
    CODE_ENTRIES,
    RIG_CHECKPOINT,
    command,
    fbx_command,
    run,
    run_folder,
    stop_strays,
)
from glaise_rig.weights import Weights


def test_run_folder_links_code_entries_and_weights(tmp_path):
    code = tmp_path / "code"
    code.mkdir()
    for entry in CODE_ENTRIES:
        (code / entry).mkdir()
    weights = Weights(tmp_path / "sk", tmp_path / "lm")
    (tmp_path / "sk" / "experiments").mkdir(parents=True)
    (tmp_path / "lm").mkdir()
    folder = run_folder(tmp_path / "work", weights, code=code)
    for entry in CODE_ENTRIES:
        link = folder / entry
        assert link.is_symlink()
        assert link.resolve() == (code / entry).resolve()
    assert (folder / "experiments").is_symlink()
    assert (folder / "experiments").resolve() == (weights.skintokens / "experiments").resolve()
    qwen = folder / "models" / "Qwen3-0.6B"
    assert qwen.is_symlink()
    assert qwen.resolve() == weights.language_model.resolve()


def test_command_starts_with_python_seeded_seed_demo_then_flags(tmp_path):
    cmd = command(tmp_path / "in", tmp_path / "out", 7, python=Path("/py"))
    assert cmd[0] == "/py"
    assert cmd[1].endswith("seeded.py")
    assert cmd[2] == "7"
    assert cmd[3] == "demo.py"
    assert "--input" in cmd
    assert str(tmp_path / "in") in cmd
    assert "--output" in cmd
    assert str(tmp_path / "out") in cmd
    assert "--use_transfer" in cmd
    assert "--model_ckpt" in cmd
    assert RIG_CHECKPOINT in cmd


def test_fbx_command_lists_python_script_source_target(tmp_path):
    a, b = tmp_path / "rig.glb", tmp_path / "rig.fbx"
    cmd = fbx_command(a, b, python=Path("/py"))
    script = Path(cmd[1])
    assert cmd == ["/py", str(script), str(a), str(b)]
    assert script.name == "glb_to_fbx.py"
    assert script.exists()
    seeded = Path(command(tmp_path, tmp_path, 0)[1])
    assert seeded.name == "seeded.py"
    assert seeded.exists()


def test_run_tells_the_child_to_read_the_checkpoints_and_to_stay_offline(tmp_path):
    lines: list[str] = []
    code = (
        "import os; print(os.environ['TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD'], "
        "os.environ['HF_HUB_OFFLINE'])"
    )
    run([sys.executable, "-c", code], cwd=tmp_path, check=lambda: None, on_line=lines.append)
    assert lines == ["1 1"]


def test_stop_strays_kills_only_processes_with_bpy_server_argument():
    stray = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)", "bpy_server.py"],
    )
    innocent = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
    )
    try:
        stop_strays()
        stray.wait(timeout=5)
        assert innocent.poll() is None
    finally:
        for child in (stray, innocent):
            child.kill()
            child.wait()
