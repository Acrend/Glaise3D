"""`serve()` as a process: environment variables, and a clean stop on SIGTERM and SIGINT.

Also the address it listens on, which is read without opening a port.
"""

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

from glaise_worker.server import listen_address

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


@pytest.mark.parametrize(
    ("listen", "address"),
    [
        ("127.0.0.1:8000", ("127.0.0.1", 8000)),
        ("0.0.0.0:8000", ("0.0.0.0", 8000)),
        ("localhost:0", ("localhost", 0)),
    ],
)
def test_a_listening_address_is_a_host_and_a_port(listen, address):
    assert listen_address(listen) == address


@pytest.mark.parametrize("listen", [":8000", "8000", "127.0.0.1", "127.0.0.1:", "127.0.0.1:http"])
def test_a_listening_address_without_a_host_or_a_port_number_is_refused(listen):
    # A worker has no access control: `:8000` must not be read as "every interface".
    with pytest.raises(ValueError) as refused:
        listen_address(listen)
    message = str(refused.value)
    assert repr(listen) in message
    assert "127.0.0.1:8000" in message and "0.0.0.0:8000" in message


@pytest.mark.parametrize("listen", [":0", "0"])  # port 0: any free one, none to reserve
def test_the_process_stops_at_once_when_its_address_names_no_host(tmp_path, listen):
    env = {
        **os.environ,
        "PYTHONPATH": str(SRC),
        "GLAISE_WORKER_LISTEN": listen,
        "GLAISE_DATA_DIR": str(tmp_path),
    }
    process = subprocess.Popen(
        [sys.executable, str(DEMO)], env=env, stderr=subprocess.PIPE, text=True
    )
    try:
        _, stderr = process.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        pytest.fail("the worker is listening on an address that names no host")
    assert process.returncode != 0
    assert "must be a host and a port" in stderr
    assert "127.0.0.1:8000" in stderr and "0.0.0.0:8000" in stderr
