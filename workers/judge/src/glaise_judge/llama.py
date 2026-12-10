"""llama.cpp's server as a child process: start it, ask it, stop it.

The model lives in that process, not in this one. Stopping the process is the only way to free
its memory for certain, and it is what `unload` does: nothing has to be taken apart by hand, and
nothing can leak from one load to the next. The weights stay in the operating system's file
cache, so loading again takes seconds.
"""

from __future__ import annotations

import collections
import json
import logging
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from glaise_worker import Cancelled, keeper

log = logging.getLogger(__name__)

BINARY = "llama-server"
START_TIMEOUT_S = 300
ANSWER_TIMEOUT_S = 600
POLL_S = 0.3
# A killed server closes its connections before it is seen as ended (it first gives back its
# memory on the card): how long a broken connection waits to learn whether the server died.
ENDING_S = 5
# The picture, the instructions and a long answer fit several times over.
CONTEXT_TOKENS = 16384


class LlamaServer:
    """One `llama-server` process at most, serving one model to this worker alone."""

    def __init__(
        self,
        binary: str = BINARY,
        port: int | None = None,
        popen: Callable[..., Any] = subprocess.Popen,
    ) -> None:
        self._binary = binary
        self._popen = popen
        # None: a free port of the loopback interface, chosen at each start. Outside a container
        # the worker shares the machine's ports with every other program (ADR 0063).
        self._fixed_port = port
        self._port = port or 0
        self._url = f"http://127.0.0.1:{self._port}"
        self._process: Any | None = None
        self._last_lines: collections.deque[str] = collections.deque(maxlen=40)

    @property
    def alive(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def command(
        self, model: Path, projector: Path, *, context_tokens: int = CONTEXT_TOKENS
    ) -> list[str]:
        return [
            self._binary,
            "--model", str(model),
            "--mmproj", str(projector),
            "--host", "127.0.0.1",
            "--port", str(self._port),
            "--n-gpu-layers", "999",  # every layer on the GPU
            "--ctx-size", str(context_tokens),
            "--parallel", "1",  # one review at a time: the whole context is for it
            "--jinja",  # the model's own chat template
            "--no-webui",
            "--temp", "0",  # greedy: the same picture gets the same review (see worker.py)
            "--top-p", "0.9",
            "--reasoning-budget", "0",  # the answer is a form to fill, not a problem to think over
        ]  # fmt: skip

    def start(
        self,
        model: Path,
        projector: Path,
        check: Callable[[], None],
        timeout_s: float = START_TIMEOUT_S,
        *,
        context_tokens: int = CONTEXT_TOKENS,
    ) -> None:
        """Start the server and wait until the model answers. `check` raises to cancel."""
        self.stop()
        self._last_lines.clear()
        self._port = self._fixed_port or _free_local_port()
        self._url = f"http://127.0.0.1:{self._port}"
        self._process = self._popen(
            self.command(model, projector, context_tokens=context_tokens),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            # A group of its own, which the keeper kills if the worker is killed first.
            start_new_session=True,
        )
        keeper.watch(self._process.pid)
        threading.Thread(
            target=self._copy_output, args=(self._process,), name="llama-output", daemon=True
        ).start()
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            try:
                check()
            except BaseException:
                self.stop()
                raise
            if not self.alive:
                raise self._stopped("while it was loading the model")
            if self._healthy():
                return
            time.sleep(POLL_S)
        self.stop()
        raise RuntimeError(f"llama-server did not answer within {timeout_s:.0f} seconds")

    def stop(self) -> None:
        """Stop the server and wait until it is gone. Harmless when it is not running."""
        process, self._process = self._process, None
        if process is None:
            return
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        keeper.forget(process.pid)

    def chat(
        self, body: dict[str, Any], check: Callable[[], None], timeout_s: float = ANSWER_TIMEOUT_S
    ) -> dict[str, Any]:
        """Send a chat completion and wait for the whole answer.

        The request runs in a thread so that `check` is asked while the model writes. A
        cancellation stops the server: it is the only way to cut an answer short, and the model
        is loaded again for the next job.
        """
        box: dict[str, Any] = {}

        def call() -> None:
            request = urllib.request.Request(
                self._url + "/v1/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={"content-type": "application/json"},
            )
            try:
                with urllib.request.urlopen(request, timeout=timeout_s) as response:
                    box["answer"] = json.load(response)
            except BaseException as error:  # handed back to the job thread
                box["error"] = error

        thread = threading.Thread(target=call, name="llama-chat", daemon=True)
        thread.start()
        while thread.is_alive():
            thread.join(POLL_S)
            try:
                check()
            except Cancelled:
                self.stop()
                raise
        if "error" in box:
            error = box["error"]
            if not isinstance(error, urllib.error.HTTPError) and self._ended_within(ENDING_S):
                # The broken connection is only the echo: the server's last words say why.
                raise self._stopped("while the model was answering") from error
            raise _explained(error)
        return box["answer"]

    def _ended_within(self, seconds: float) -> bool:
        """True when the server process has ended, or ends in the time given."""
        deadline = time.monotonic() + seconds
        while self.alive and time.monotonic() < deadline:
            time.sleep(POLL_S)
        return not self.alive

    def _healthy(self) -> bool:
        try:
            with urllib.request.urlopen(self._url + "/health", timeout=2) as response:
                return response.status == 200
        except (OSError, urllib.error.URLError):
            return False  # not listening yet, or still loading the model (503)

    def _copy_output(self, process: Any) -> None:
        """Pass the server's log on to the worker's own, and remember how it ended."""
        for line in process.stdout:
            self._last_lines.append(line.rstrip())
            sys.stderr.write(line)

    def _stopped(self, when: str) -> Exception:
        """The error for a server that ended by itself: its last lines, and memory if it ran out."""
        time.sleep(0.1)  # let the output thread read the last lines
        tail = " | ".join(line for line in list(self._last_lines)[-4:] if line)
        message = f"llama-server stopped {when}: {tail or 'no output'}"
        if "out of memory" in " ".join(self._last_lines).lower():
            return MemoryError(message)
        return RuntimeError(message)


def _free_local_port() -> int:
    """A port nobody listens on, chosen by the system. Another program could take it before the
    server does: the server then fails to start, and says so in the error of the load."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _explained(error: BaseException) -> BaseException:
    """Add the body of an HTTP error to its message: llama.cpp says there what it refused."""
    if isinstance(error, urllib.error.HTTPError):
        try:
            detail = error.read().decode("utf-8", errors="replace")[:300]
        except OSError:
            detail = ""
        return RuntimeError(f"llama-server answered {error.code}: {detail or error.reason}")
    return error
