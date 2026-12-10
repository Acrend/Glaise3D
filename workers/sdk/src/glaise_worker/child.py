"""Run a tool as a child process for the time of a job.

Some models come as a command line with an environment of their own. A worker runs such a tool
as a child process: its memory is certainly free when it ends, and none of its code is imported
by the worker. This module is the part every such worker needs: start the tool, follow what it
prints, stop it when the job is cancelled, and leave nothing behind.
"""

from __future__ import annotations

import collections
import contextlib
import logging
import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from . import keeper

log = logging.getLogger(__name__)

POLL_S = 0.3
# How many of the last lines a tool printed are quoted when it fails.
LAST_LINES = 40


class ChildFailed(RuntimeError):
    """The child process ended badly. The message holds the end of what it printed."""


def run(
    command: list[str],
    cwd: Path,
    check: Callable[[], None],
    *,
    name: str | None = None,
    on_line: Callable[[str], None] | None = None,
    env: Mapping[str, str] | None = None,
    timeout_s: float = 1800.0,
    popen: Callable[..., Any] = subprocess.Popen,
) -> None:
    """Run a command to its end.

    `check` is called while waiting and may raise to stop the tool: pass `job.check`, and a
    cancelled job stops its tool within a moment. `on_line` receives each line the tool prints;
    it is called from another thread, so it should only record what it sees. `env` is added to
    the worker's own environment. `name` is how the tool is called in error messages.

    Whatever ends the wait (success, failure, cancellation, time), nothing of the process is
    left: it runs in a process group of its own, which is killed as a whole, also when its first
    process has ended by itself (only what moved itself to another group escapes), and also when
    the worker itself is killed (see `keeper`). Its temporary
    files go to `cwd / "tmp"`: a caller that removes `cwd` after the job removes them too.
    """
    name = name or Path(command[0]).name
    scratch = Path(cwd) / "tmp"
    scratch.mkdir(exist_ok=True)
    environment = {**os.environ, "PYTHONUNBUFFERED": "1", "TMPDIR": str(scratch), **(env or {})}
    log.info("starting %s: %s", name, " ".join(command))
    process = popen(
        command,
        cwd=cwd,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    )
    keeper.watch(process.pid)
    last_lines: collections.deque[str] = collections.deque(maxlen=LAST_LINES)

    def read() -> None:
        for line in process.stdout:
            line = line.rstrip()
            if not line:
                continue
            last_lines.append(line)
            log.info("| %s", line[:300])
            if on_line:
                on_line(line)

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout_s
    try:
        while not _has_ended(process):
            check()
            if time.monotonic() > deadline:
                raise ChildFailed(f"{name} gave no result after {timeout_s:.0f} s and was stopped")
            time.sleep(POLL_S)
    finally:
        _stop(process)
    reader.join(timeout=5)
    if process.returncode != 0:
        tail = "\n".join(last_lines) or "it printed nothing"
        raise ChildFailed(f"{name} ended with code {process.returncode}:\n{tail}")


def _has_ended(process: Any) -> bool:
    """Whether the process has ended, without collecting its end.

    Until its end is collected, the number of a process, which is also the number of its group
    here, is given to no other: `_stop` can kill the group by that number and never hit a
    stranger. `process.poll()` would collect it.
    """
    flags = os.WEXITED | os.WNOHANG | os.WNOWAIT
    return os.waitid(os.P_PID, process.pid, flags) is not None


def _stop(process: Any) -> None:
    """Kill everything in the group of the process, then collect the end of the process."""
    # Always, not only while the process runs: one that has ended may have left others of its
    # group behind (a tool that starts a helper in the background), and they hold its output.
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()
    keeper.forget(process.pid)
