"""Fakes for the unit tests: no GPU, no TRELLIS.2, no network."""

from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

from glaise_shape.backend import Folders, Latent
from glaise_shape.worker import SamplingProgress, ShapeWorker
from glaise_worker import Job
from glaise_worker.protocol import Progress

# An export turns on PyTorch's deterministic kernels, which imports its compiler, which names its
# cache folder after the user. The test container runs under a user id that has no name.
os.environ.setdefault("TORCHINDUCTOR_CACHE_DIR", str(Path(tempfile.gettempdir()) / "torchinductor"))


class FakeBackend:
    """Records what the worker asks, and runs the sampling loops TRELLIS.2 would report."""

    def __init__(self) -> None:
        self.opened: list[Folders] = []
        self.moves: list[str] = []
        self.cut_outs: list[Image.Image] = []
        self.generated: list[dict[str, Any]] = []
        self.decoded: list[Latent] = []
        self.released = 0
        self.steps_per_loop = 3

    def open_pipeline(self, folders: Folders) -> object:
        self.opened.append(folders)
        return object()

    def to_gpu(self, pipe: Any) -> None:
        self.moves.append("gpu")

    def to_ram(self, pipe: Any) -> None:
        self.moves.append("ram")

    def cut_out(self, pipe: Any, picture: Image.Image) -> Image.Image:
        self.cut_outs.append(picture)
        result = picture.convert("RGBA")
        result.putalpha(Image.new("L", picture.size, 255))
        return result

    def generate(self, pipe, picture, resolution, seed, on_step, geometry=None):
        self.generated.append(
            {"picture": picture, "resolution": resolution, "seed": seed, "geometry": geometry}
        )
        loops = [SamplingProgress.STRUCTURE]
        loops += [SamplingProgress.SHAPE] * (1 if resolution == 512 else 2)
        loops.append(SamplingProgress.TEXTURE)
        for desc in loops:
            on_step(desc, 0, self.steps_per_loop)
            for done in range(1, self.steps_per_loop + 1):
                on_step(desc, done, self.steps_per_loop)
        latent = Latent(
            shape=np.ones((4, 2), dtype=np.float32),
            texture=np.zeros((4, 3), dtype=np.float32),
            coords=np.zeros((4, 4), dtype=np.int32),
            grid_size=resolution,
        )
        return "mesh", latent

    def decode(self, pipe: Any, latent: Latent) -> str:
        self.decoded.append(latent)
        return "mesh"

    def release(self) -> None:
        self.released += 1


@pytest.fixture
def backend() -> FakeBackend:
    return FakeBackend()


@pytest.fixture
def folders(tmp_path: Path) -> Folders:
    return Folders(*(tmp_path / name for name in ("trellis", "decoder", "encoder")))


@pytest.fixture
def weight_reads() -> list[int]:
    return []


@pytest.fixture
def worker(backend: FakeBackend, folders: Folders, weight_reads: list[int]) -> ShapeWorker:
    def find_weights(job: Job) -> Folders:
        weight_reads.append(1)
        return folders

    worker = ShapeWorker(backend=backend, find_weights=find_weights)
    worker._cutouts.cut = lambda selected, image, job: backend.cut_out(None, image)
    return worker


def make_job(tmp_path: Path, cancel: threading.Event | None = None) -> tuple[Job, list[Progress]]:
    seen: list[Progress] = []
    output = tmp_path / "jobs" / "j"
    output.mkdir(parents=True, exist_ok=True)
    return Job("j", tmp_path, output, cancel or threading.Event(), seen.append), seen
