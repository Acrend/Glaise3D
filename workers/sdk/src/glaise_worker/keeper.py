"""Ends the processes a worker started when the worker ends, however it ends.

A worker starts processes of its own: llama.cpp's server, the command lines of the rig and
animation tools, and what those start in turn. Each runs in a process group of its own, so that
it can be stopped as a whole. In a container nothing of them outlives the worker: the container
ends with it. A worker started as a plain process of the machine (ADR 0063) has no such frame,
and a worker that is killed cannot stop anything itself.

So, on the first child, the worker starts a small keeper: a second Python process that reads the
groups to watch from a pipe. When the worker ends, in good order or killed, the system closes the
pipe; the keeper then kills every group still on its list and ends. A group is taken off the list
once the worker has stopped it itself, so that a number the system gives again to another
process is never killed by mistake.

The keeper is a child of the worker in the worker's own group: the control plane that stops the
worker leaves it alone, and it ends a moment later, once it has read the end of the pipe.
"""

from __future__ import annotations

import contextlib
import logging
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import IO

log = logging.getLogger(__name__)

_lock = threading.Lock()
_pipe: IO[str] | None = None


def watch(group: int) -> None:
    """Kill process group `group` when this worker ends, unless `forget` is called first."""
    _send(f"+{group}")


def forget(group: int) -> None:
    """The group is stopped: its number may soon belong to another process."""
    _send(f"-{group}")


def _send(line: str) -> None:
    global _pipe
    with _lock:
        if _pipe is None:
            # In the worker's group, with the worker's output; it finds this package where the
            # worker found it, however that was.
            package_root = str(Path(__file__).resolve().parent.parent)
            path = os.pathsep.join(filter(None, (package_root, os.environ.get("PYTHONPATH"))))
            keeper = subprocess.Popen(
                [sys.executable, "-m", "glaise_worker.keeper"],
                stdin=subprocess.PIPE,
                text=True,
                env={**os.environ, "PYTHONPATH": path},
            )
            _pipe = keeper.stdin
        assert _pipe is not None
        try:
            _pipe.write(line + "\n")
            _pipe.flush()
        except OSError:
            # A keeper that died leaves the children to the worker alone: no job fails for it.
            log.warning("the keeper of child processes is gone: %s was not given to it", line)


def keep(lines: IO[str], kill: object = os.killpg) -> set[int]:
    """The keeper itself: follow the list until the pipe ends, then kill what is left on it.

    Returns the groups it tried to kill (for the tests).
    """
    groups: set[int] = set()
    for line in lines:
        line = line.strip()
        if line.startswith("+"):
            groups.add(int(line[1:]))
        elif line.startswith("-"):
            groups.discard(int(line[1:]))
    for group in groups:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            kill(group, signal.SIGKILL)  # type: ignore[operator]
    return groups


if __name__ == "__main__":
    # A Ctrl-C in the terminal of a control plane run by hand reaches every process of the group
    # in front: the keeper must outlive the worker, not stop before it.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    keep(sys.stdin)
