"""SkinTokens as a child process: one run draws one rig per copy of the model it is given.

SkinTokens is a command line with its own Python environment (`/opt/tool`, see
docker/workers/rig.Dockerfile). It lives for the time of one job: its memory is certainly free
afterwards, and nothing of its code is imported here (ADR 0021).

It looks for its checkpoints beside its code, under names it chose. The code is read-only in
the image and the checkpoints are in the models volume, so each run gets a folder of links that
puts both under one roof, and runs there.

It draws by sampling: given several copies of one model it gives as many different rigs, after
loading its weights once. That is how several tries are made.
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
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .weights import RIG_CHECKPOINT, Weights

log = logging.getLogger(__name__)

TOOL_PYTHON = Path("/opt/tool/bin/python")
CODE = Path("/opt/skintokens")
TOOLS = Path(__file__).parent / "tools"
# What SkinTokens reads from its own folder. `experiments` and `models` are the weights.
CODE_ENTRIES = ("demo.py", "bpy_server.py", "src", "configs")
POLL_S = 0.3
# A rig takes about 35 s once the weights are read, which takes about 30 s. Beyond this the
# process is stuck, not slow.
TIMEOUT_S = 1800
# What SkinTokens prints when a rig is written, and when one could not be: it then goes on with
# the next model, so a run may end well with fewer rigs than it was asked for.
EXPORTED = "[OK] Exported:"
FAILED = "[Error]"


class ToolFailed(RuntimeError):
    """The child process ended badly. The message holds the end of what it printed."""


def run_folder(work: Path, weights: Weights, code: Path = CODE) -> Path:
    """A folder that looks like SkinTokens' own, with the weights where it expects them."""
    folder = work / "skintokens"
    (folder / "models").mkdir(parents=True)
    for entry in CODE_ENTRIES:
        (folder / entry).symlink_to(code / entry)
    (folder / "experiments").symlink_to(weights.skintokens / "experiments")
    (folder / "models" / "Qwen3-0.6B").symlink_to(weights.language_model)
    return folder


def command(inputs: Path, outputs: Path, seed: int, python: Path = TOOL_PYTHON) -> list[str]:
    """Rig every model of `inputs` into `outputs`, drawing from `seed` on."""
    return [
        str(python), str(TOOLS / "seeded.py"), str(seed), "demo.py",
        "--input", str(inputs),
        "--output", str(outputs),
        "--model_ckpt", RIG_CHECKPOINT,
        # Carries the rig over to the model as it was given, textures included, instead of
        # writing the simplified mesh the skeleton was computed on.
        "--use_transfer",
    ]  # fmt: skip


def fbx_command(source: Path, target: Path, python: Path = TOOL_PYTHON) -> list[str]:
    return [str(python), str(TOOLS / "glb_to_fbx.py"), str(source), str(target)]


def run(
    command: list[str],
    cwd: Path,
    check: Callable[[], None],
    on_line: Callable[[str], None] | None = None,
    popen: Callable[..., Any] = subprocess.Popen,
    timeout_s: float = TIMEOUT_S,
) -> None:
    """Run a command to its end. `check` is called while waiting and may raise to stop it.

    Whatever ends the wait (success, failure, cancellation, time), nothing of the process is
    left behind: SkinTokens starts a helper of its own (a Blender server) in another process
    group, which its parent only stops when it ends normally.
    """
    env = dict(os.environ)
    # The checkpoints hold their configuration as Python objects, which PyTorch refuses to read
    # by default since 2.6. They come from the official repository at a pinned revision, and are
    # read as SkinTokens itself reads them.
    env["TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    # Everything the tool reads is on disk before it starts (`weights.py`): a file it would
    # fetch by itself is a mistake to see, not a download to wait for.
    env["HF_HUB_OFFLINE"] = "1"
    # Blender and SkinTokens leave temporary files behind, more so when they are stopped. They
    # go where the job's own folder is, and are removed with it.
    scratch = Path(cwd) / "tmp"
    scratch.mkdir(exist_ok=True)
    env["TMPDIR"] = str(scratch)
    log.info("starting: %s", " ".join(command))
    process = popen(
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    )
    last_lines: collections.deque[str] = collections.deque(maxlen=40)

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
        while process.poll() is None:
            check()
            if time.monotonic() > deadline:
                raise ToolFailed(f"no result after {timeout_s:.0f} s: {command[1]} was stopped")
            time.sleep(POLL_S)
    finally:
        _stop(process)
        stop_strays()
    reader.join(timeout=5)
    if process.returncode != 0:
        tail = "\n".join(last_lines) or "it printed nothing"
        raise ToolFailed(f"{Path(command[1]).name} ended with code {process.returncode}:\n{tail}")


def _stop(process: Any) -> None:
    """Kill the process and everything in its group, if it still runs."""
    if process.poll() is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def stop_strays(proc: Path = Path("/proc")) -> None:
    """Kill a Blender server of SkinTokens that outlived its parent.

    It holds a fixed port: left alone, it would answer the next run with the state of the last.
    This worker runs one job at a time in its own container, so any such process is a stray.
    """
    for entry in proc.iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            arguments = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue  # it ended meanwhile
        if b"bpy_server.py" in arguments:
            with contextlib.suppress(ProcessLookupError):
                os.kill(int(entry.name), signal.SIGKILL)
