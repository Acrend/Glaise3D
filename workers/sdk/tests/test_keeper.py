"""The keeper: the groups of a worker's children end with the worker, even a killed one."""

from __future__ import annotations

import io
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from glaise_worker import keeper


def test_the_keeper_kills_the_groups_still_listed_when_its_pipe_ends():
    killed: list[tuple[int, int]] = []
    lines = io.StringIO("+100\n+200\n-100\n+300\n")
    left = keeper.keep(lines, kill=lambda group, signum: killed.append((group, signum)))
    assert left == {200, 300}
    assert sorted(killed) == [(200, signal.SIGKILL), (300, signal.SIGKILL)]


def test_a_group_that_is_already_gone_is_no_error():
    def gone(_group: int, _signum: int) -> None:
        raise ProcessLookupError

    assert keeper.keep(io.StringIO("+100\n"), kill=gone) == {100}


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A zombie still answers: read its state.
    with open(f"/proc/{pid}/stat") as stat:
        return stat.read().rsplit(")", 1)[1].split()[0] != "Z"


def test_a_killed_worker_takes_the_groups_of_its_children_with_it(tmp_path: Path):
    """A worker in its own process starts a child in a group of its own, then is killed."""
    pid_file = tmp_path / "child.pid"
    worker = f"""
import subprocess, sys, time
from glaise_worker import keeper
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                         start_new_session=True)
keeper.watch(child.pid)
open({str(pid_file)!r}, "w").write(str(child.pid))
time.sleep(60)
"""
    package_root = Path(keeper.__file__).resolve().parent.parent
    env = {**os.environ, "PYTHONPATH": str(package_root)}
    process = subprocess.Popen([sys.executable, "-c", worker], env=env)
    try:
        deadline = time.monotonic() + 10
        while not pid_file.exists() or not pid_file.read_text():
            assert time.monotonic() < deadline, "the worker never started its child"
            time.sleep(0.05)
        child = int(pid_file.read_text())
        assert alive(child)
        process.kill()
        process.wait()
        deadline = time.monotonic() + 10
        while alive(child):
            assert time.monotonic() < deadline, "the child outlived its killed worker"
            time.sleep(0.05)
    finally:
        process.kill()
