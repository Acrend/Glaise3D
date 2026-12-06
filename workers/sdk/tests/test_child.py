"""Running a tool as a child process: lines, failure, cancellation, time limit, leftovers."""

from __future__ import annotations

import subprocess
import sys
import time

import pytest

from glaise_worker.child import ChildFailed, run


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


def test_run_gives_the_child_a_temporary_folder_inside_its_own(tmp_path):
    lines: list[str] = []
    code = "import tempfile; print(tempfile.gettempdir())"
    run([sys.executable, "-c", code], cwd=tmp_path, check=lambda: None, on_line=lines.append)
    assert lines == [str(tmp_path / "tmp")]


def test_run_raises_with_the_exit_code_and_the_last_lines(tmp_path):
    code = "import sys; print('boom'); sys.exit(3)"
    with pytest.raises(ChildFailed, match=r"code 3.*\nboom"):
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
    with pytest.raises(ChildFailed, match="no result"):
        run(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            cwd=tmp_path,
            check=lambda: None,
            timeout_s=0.5,
        )


def test_run_adds_the_given_variables_to_the_environment(tmp_path):
    lines: list[str] = []
    code = "import os; print(os.environ['GLAISE_TEST'], os.environ['PYTHONUNBUFFERED'])"
    run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        check=lambda: None,
        on_line=lines.append,
        env={"GLAISE_TEST": "yes"},
    )
    assert lines == ["yes 1"]


def test_run_names_the_tool_in_its_error(tmp_path):
    command = [sys.executable, "-c", "raise SystemExit(1)"]
    with pytest.raises(ChildFailed, match=r"^the tool ended with code 1"):
        run(command, tmp_path, lambda: None, name="the tool")
