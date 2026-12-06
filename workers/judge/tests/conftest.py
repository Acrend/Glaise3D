"""Fakes for the unit tests: no GPU, no llama.cpp, no network."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from glaise_judge.worker import JudgeWorker
from glaise_worker import Job
from glaise_worker.protocol import Progress

# What a careful model answers for a clean picture of an object.
GOOD_ANSWER: dict[str, Any] = {
    "description": "A blue teapot on a white background.",
    "criteria": {
        "anatomy": {"finding": "No living being.", "mark": None},
        "structure": {"finding": "Handle, spout and lid are whole.", "mark": 9},
        "cleanliness": {"finding": "Sharp.", "mark": 9},
        "fidelity": {"finding": "It is the teapot that was asked for.", "mark": 8},
        "ready_for_3d": {"finding": "One object, whole, plain background.", "mark": 9},
    },
    "defects": [],
    "summary": "Ready for 3D.",
}


# What it answers for a clean 3D model of an object, shown with its reference picture.
GOOD_MODEL_ANSWER: dict[str, Any] = {
    "description": "A blue teapot seen from six sides.",
    "criteria": {
        "geometry": {"finding": "A full volume, the handle is whole.", "mark": 8},
        "all_sides": {"finding": "The back is plausible.", "mark": 9},
        "anatomy": {"finding": "No living being.", "mark": None},
        "fidelity": {"finding": "The front view matches the picture.", "mark": 9},
        "textures": {"finding": "A slight smear under the spout.", "mark": 7},
    },
    "defects": [{"severity": "minor", "description": "A slight smear under the spout."}],
    "summary": "A clean model.",
}


class FakeServer:
    """Stands for llama.cpp's server: records what it is asked and answers with `answer`."""

    def __init__(self, answer: Any = None) -> None:
        self.alive = False
        self.started: list[tuple[Path, Path]] = []
        self.contexts: list[int] = []
        self.stopped = 0
        self.bodies: list[dict[str, Any]] = []
        self.text = json.dumps(GOOD_ANSWER if answer is None else answer)

    def start(self, model: Path, projector: Path, check: Any, *, context_tokens: int) -> None:
        check()
        self.alive = True
        self.started.append((model, projector))
        self.contexts.append(context_tokens)

    def stop(self) -> None:
        self.alive = False
        self.stopped += 1

    def chat(self, body: dict[str, Any], check: Any) -> dict[str, Any]:
        if not self.alive:  # as the real one: nothing listens when the process is gone
            raise ConnectionRefusedError("llama-server is not running")
        self.bodies.append(body)
        check()
        return {"choices": [{"message": {"content": self.text}}]}


def make_job(tmp_path: Path, cancel: threading.Event | None = None) -> tuple[Job, list[Progress]]:
    seen: list[Progress] = []
    output = tmp_path / "jobs" / "j"
    output.mkdir(parents=True, exist_ok=True)
    return Job("j", tmp_path, output, cancel or threading.Event(), seen.append), seen


@pytest.fixture
def server() -> FakeServer:
    return FakeServer()


@pytest.fixture
def worker(server: FakeServer, tmp_path: Path) -> JudgeWorker:
    files = (tmp_path / "model.gguf", tmp_path / "mmproj.gguf")
    return JudgeWorker(server=server, find_weights=lambda _job: files)


@pytest.fixture
def teapot(tmp_path: Path) -> str:
    """A small picture in the data directory; returns its path as a parameter names it."""
    folder = tmp_path / "jobs" / "picture"
    folder.mkdir(parents=True)
    Image.new("RGB", (64, 48), (30, 60, 200)).save(folder / "image.png")
    return "jobs/picture/image.png"


@pytest.fixture
def board(tmp_path: Path) -> str:
    """A board of views as a model job leaves it; returns its path as a parameter names it."""
    folder = tmp_path / "jobs" / "model"
    folder.mkdir(parents=True)
    Image.new("RGB", (300, 400), (235, 235, 235)).save(folder / "views.png")
    return "jobs/model/views.png"
