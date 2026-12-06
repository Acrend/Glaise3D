"""Fakes for the unit tests: no GPU, no SkinTokens, no Blender, no network."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from rigs import write_rig

from glaise_rig.weights import Weights
from glaise_rig.worker import RigWorker
from glaise_worker import Job
from glaise_worker.protocol import Progress


class FakeTool:
    """Stands for the `skintokens` module: writes small rigs where SkinTokens would.

    `leaks` holds the leak of the rig each try gets, in order: `(0.3, 0.0)` makes the second
    try the better one. A try without a leak of its own writes nothing, as a run that failed.
    """

    EXPORTED = "[OK] Exported:"
    FAILED = "[Error]"

    def __init__(self, leaks: tuple[float, ...] = (0.0, 0.0, 0.0)) -> None:
        self.leaks = leaks
        self.commands: list[list[str]] = []

    def run_folder(self, work: Path, weights: Weights) -> Path:
        folder = work / "skintokens"
        folder.mkdir()
        return folder

    def command(self, inputs: Path, outputs: Path, seed: int) -> list[str]:
        return ["rig", str(inputs), str(outputs), str(seed)]

    def fbx_command(self, source: Path, target: Path) -> list[str]:
        return ["fbx", str(source), str(target)]

    def run(
        self,
        command: list[str],
        cwd: Path,
        check: Any,
        on_line: Any = None,
        name: str = "SkinTokens",
    ) -> None:
        self.commands.append(command)
        check()
        if command[0] == "fbx":
            Path(command[2]).write_bytes(b"Kaydara FBX Binary  \0")
            return
        inputs, outputs = Path(command[1]), Path(command[2])
        for source, leak in zip(sorted(inputs.glob("*.glb")), self.leaks, strict=False):
            target = write_rig(outputs / source.name, leak=leak)
            if on_line:
                on_line(f"{self.EXPORTED} {target}")
            check()


def make_job(
    tmp_path: Path, cancel: threading.Event | None = None, job_id: str = "j"
) -> tuple[Job, list[Progress]]:
    seen: list[Progress] = []
    output = tmp_path / "jobs" / job_id
    output.mkdir(parents=True, exist_ok=True)
    return Job(job_id, tmp_path, output, cancel or threading.Event(), seen.append), seen


@pytest.fixture
def tool() -> FakeTool:
    return FakeTool()


def make_worker(tmp_path: Path, tool: FakeTool) -> RigWorker:
    files = Weights(tmp_path / "skintokens", tmp_path / "language-model")
    return RigWorker(tool=tool, find_weights=lambda _job: files)


@pytest.fixture
def worker(tool: FakeTool, tmp_path: Path) -> RigWorker:
    return make_worker(tmp_path, tool)


@pytest.fixture
def model(tmp_path: Path) -> str:
    """A 3D model in the data directory; returns its path as a parameter names it."""
    write_rig(tmp_path / "jobs" / "model" / "model.glb")
    return "jobs/model/model.glb"
