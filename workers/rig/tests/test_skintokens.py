"""The child process that runs SkinTokens: links, command lines, and running it."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

from glaise_rig.skintokens import (
    CODE_ENTRIES,
    RIG_CHECKPOINT,
    ToolFailed,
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


def test_run_returns_none_and_forwards_lines_from_a_child(tmp_path):
    lines: list[str] = []
    code = "print('hello'); print('world')"
    run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        check=lambda: None,
        on_line=lines.append,
    )
    assert lines == ["hello", "world"]


def test_run_executes_the_child_in_the_given_cwd(tmp_path):
    target = tmp_path / "subdir"
    target.mkdir()
    lines: list[str] = []
    run(
        [sys.executable, "-c", "import os; print(os.getcwd())"],
        cwd=target,
        check=lambda: None,
        on_line=lines.append,
    )
    assert lines[0] == str(target.resolve())


def test_run_tells_the_child_to_read_the_checkpoints_and_to_stay_offline(tmp_path):
    lines: list[str] = []
    code = (
        "import os; print(os.environ['TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD'], "
        "os.environ['HF_HUB_OFFLINE'])"
    )
    run([sys.executable, "-c", code], cwd=tmp_path, check=lambda: None, on_line=lines.append)
    assert lines == ["1 1"]


def test_run_gives_the_child_a_temporary_folder_inside_its_own(tmp_path):
    lines: list[str] = []
    code = "import tempfile; print(tempfile.gettempdir())"
    run([sys.executable, "-c", code], cwd=tmp_path, check=lambda: None, on_line=lines.append)
    assert lines == [str(tmp_path / "tmp")]


def test_run_raises_tool_failed_with_code_and_output(tmp_path):
    code = "import sys; print('boom'); sys.exit(3)"
    with pytest.raises(ToolFailed, match=r"code 3.*\nboom"):
        run(
            [sys.executable, "-c", code],
            cwd=tmp_path,
            check=lambda: None,
        )


def test_run_stops_a_sleeping_child_when_check_raises(tmp_path):
    class MyCancel(RuntimeError):
        pass

    call_count = 0

    def check() -> None:
        nonlocal call_count
        call_count += 1
        if call_count >= 2:
            raise MyCancel("cancelled")

    children: list[subprocess.Popen] = []

    def popen(*args, **kwargs):
        children.append(subprocess.Popen(*args, **kwargs))
        return children[-1]

    start = time.monotonic()
    with pytest.raises(MyCancel):
        run(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            cwd=tmp_path,
            check=check,
            popen=popen,
        )
    assert time.monotonic() - start < 5
    assert children[0].poll() is not None  # nothing of the child is left behind


def test_run_times_out_a_sleeping_child(tmp_path):
    with pytest.raises(ToolFailed, match="no result"):
        run(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            cwd=tmp_path,
            check=lambda: None,
            timeout_s=0.5,
        )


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
