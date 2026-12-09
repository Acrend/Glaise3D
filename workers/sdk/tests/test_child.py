"""Running a tool as a child process: lines, failure, cancellation, time limit, leftovers."""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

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


@pytest.mark.parametrize("exit_code", [0, 3])
def test_run_stops_a_background_sleep_after_the_shell_exits(tmp_path, exit_code):
    pid_file = tmp_path / "sleep.pid"
    # The background process is a loop that says itself that it runs, in a file, and the shell
    # waits for that file before it ends. Seeing the process alive from `on_line` would be a
    # race: the lines are read by another thread, which may come after `run` has already killed
    # the group.
    script = (
        "(echo ran > ran; while :; do sleep 1; done) & "
        'echo "$!" > sleep.pid; '
        "until [ -s ran ]; do sleep 0.01; done; "
        f"echo started; exit {exit_code}"
    )
    command = ["sh", "-c", script]

    def is_running(pid: int) -> bool:
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
        except (FileNotFoundError, ProcessLookupError):
            return False
        # An orphan can already be dead while it waits for its new parent to reap it.
        return stat.rsplit(")", 1)[1].split()[0] != "Z"

    expected = (
        pytest.raises(ChildFailed, match=r"code 3.*\nstarted")
        if exit_code
        else contextlib.nullcontext()
    )
    start = time.monotonic()
    try:
        with expected:
            run(command, cwd=tmp_path, check=lambda: None, timeout_s=30)
        elapsed = time.monotonic() - start
        assert (tmp_path / "ran").read_text() == "ran\n", "no background process: nothing tested"
        pid = int(pid_file.read_text())
        deadline = time.monotonic() + 5
        while is_running(pid) and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not is_running(pid), f"background sleep {pid} survived after {elapsed:.2f} s"
        # With the sleep alive, `run` waits five seconds for the output it still holds.
        assert elapsed < 4
    finally:
        if pid_file.exists():
            pid = int(pid_file.read_text())
            if is_running(pid):
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)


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
