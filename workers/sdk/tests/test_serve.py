"""`serve()` as a process: environment variables, and a clean stop on SIGTERM and SIGINT."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[2] / "examples" / "demo_worker.py"
SRC = Path(__file__).resolve().parents[1] / "src"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.mark.parametrize("stop", [signal.SIGTERM, signal.SIGINT])
def test_the_process_serves_from_its_environment_and_stops_on_a_signal(tmp_path, stop):
    port = free_port()
    env = {
        **os.environ,
        "PYTHONPATH": str(SRC),
        "GLAISE_WORKER_LISTEN": f"127.0.0.1:{port}",
        "GLAISE_DATA_DIR": str(tmp_path),
        "GLAISE_DEMO_SPEED": "0.02",
    }
    process = subprocess.Popen([sys.executable, str(DEMO)], env=env, stderr=subprocess.PIPE)
    try:
        manifest = None
        deadline = time.monotonic() + 10
        while manifest is None and time.monotonic() < deadline:
            try:
                url = f"http://127.0.0.1:{port}/v1/manifest"
                with urllib.request.urlopen(url, timeout=1) as response:
                    manifest = json.loads(response.read())
            except OSError:
                time.sleep(0.02)
        assert manifest and manifest["name"] == "demo"

        process.send_signal(stop)
        assert process.wait(timeout=10) == 0
    finally:
        if process.poll() is None:
            process.kill()
        process.stderr.close()
