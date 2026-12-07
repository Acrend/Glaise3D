"""Test helpers: a worker served over real HTTP on an ephemeral port, and a client for it.

Every answer the client receives is validated against `protocol/worker-v1.openapi.json`, so each
test that talks to a worker is also a contract test.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from demo_worker import DemoWorker
from jsonschema import Draft202012Validator

from glaise_worker import Job, Worker, create_server
from glaise_worker.protocol import Progress

OPENAPI = json.loads(
    (Path(__file__).resolve().parents[3] / "protocol" / "worker-v1.openapi.json").read_text()
)
# Statuses that every operation may answer without documenting them one by one.
GENERIC_ERRORS = {400, 404, 500}


def validator(schema_name: str) -> Draft202012Validator:
    """A validator for `#/components/schemas/<name>` (OpenAPI 3.1 is JSON Schema 2020-12)."""
    return Draft202012Validator(
        {"$ref": f"#/components/schemas/{schema_name}", "components": OPENAPI["components"]}
    )


def validate_answer(method: str, path: str, status: int, body: Any) -> None:
    """Check an answer against the schema the document gives for this operation and status."""
    operation = OPENAPI["paths"].get(path, {}).get(method.lower(), {})
    documented = operation.get("responses", {}).get(str(status))
    if documented is None:
        assert status in GENERIC_ERRORS, f"{method} {path} answered undocumented status {status}"
        schema_name = "ErrorInfo"
    else:
        reference = documented["content"]["application/json"]["schema"]["$ref"]
        schema_name = reference.rsplit("/", 1)[1]
    validator(schema_name).validate(body)
    if status >= 400:
        assert "Traceback" not in json.dumps(body), "a stack trace reached the client"


def _refuse_constant(name: str) -> Any:
    """`NaN` and `Infinity` are Python's, not JSON: the control plane cannot read them."""
    raise AssertionError(f"the worker answered {name}, which is not JSON")


class Client:
    def __init__(self, base: str, data_dir: Path) -> None:
        self.base = base
        self.data_dir = data_dir

    def call(
        self,
        method: str,
        path: str,
        body: Any = None,
        raw: bytes | None = None,
        headers: dict[str, str] | None = None,
    ):
        """Send a request as the control plane does, or with other `headers` in place."""
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        request = urllib.request.Request(self.base + path, data=data, method=method)
        for name, value in ({"Content-Type": "application/json"} | (headers or {})).items():
            request.add_header(name, value)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                status, payload = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, payload = error.code, error.read()
        answer = json.loads(payload, parse_constant=_refuse_constant)
        validate_answer(method, path.split("?")[0], status, answer)
        return status, answer

    def get(self, path: str):
        return self.call("GET", path)

    def post(self, path: str, body: Any = None):
        return self.call("POST", path, {} if body is None else body)

    def status(self) -> dict:
        return self.get("/v1/status")[1]

    def run(self, job_id: str, task: str = "demo.generate", params: Any = None, **extra: Any):
        body = {
            "job_id": job_id,
            "task": task,
            "params": {"prompt": "a red <fox>"} if params is None else params,
            "output_dir": f"jobs/{job_id}",
        }
        return self.post("/v1/run", {**body, **extra})

    def wait(self, timeout: float = 15.0) -> tuple[dict, list[tuple[str, float]]]:
        """Poll until the job ends. Returns it with every (stage, fraction) seen on the way."""
        seen: list[tuple[str, float]] = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = self.status()["job"]
            seen.append((job["progress"]["stage"], job["progress"]["fraction"]))
            if job["state"] != "running":
                return job, seen
            time.sleep(0.005)
        raise AssertionError(f"the job did not finish within {timeout} s")


@pytest.fixture
def start(tmp_path: Path):
    """Start a worker (the demo worker at the given speed by default); stopped after the test."""
    servers = []

    def start(worker: Worker | None = None, speed: float = 0.02) -> Client:
        server = create_server(worker or DemoWorker(speed=speed), data_dir=tmp_path)
        threading.Thread(
            target=lambda: server.serve_forever(poll_interval=0.01), daemon=True
        ).start()
        servers.append(server)
        host, port = server.server_address[:2]
        return Client(f"http://{host}:{port}", tmp_path)

    yield start
    for server in servers:
        server.shutdown()
        server.close()


@pytest.fixture
def fast(start) -> Client:
    """A demo worker whose jobs take a fraction of a second."""
    return start(speed=0.02)


@pytest.fixture
def slow(start) -> Client:
    """A demo worker whose jobs take about a second: time to cancel or to collide with one."""
    return start(speed=0.4)


def make_job(tmp_path: Path, cancel: threading.Event | None = None) -> tuple[Job, list[Progress]]:
    """A job whose reports are collected in a list; `tmp_path` is its data directory."""
    seen: list[Progress] = []
    output = tmp_path / "jobs" / "j"
    output.mkdir(parents=True, exist_ok=True)
    return Job("j", tmp_path, output, cancel or threading.Event(), seen.append), seen
