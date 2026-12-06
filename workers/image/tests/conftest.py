"""Fakes for the unit tests: no GPU, no torch, no network."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from glaise_image.worker import ImageWorker
from glaise_worker import Job
from glaise_worker.protocol import Progress


class FakeParameter:
    def __init__(self, megabytes: int) -> None:
        self._bytes = megabytes * 1024 * 1024

    def numel(self) -> int:
        return self._bytes

    def element_size(self) -> int:
        return 1


class FakeComponent:
    def __init__(self, megabytes: int) -> None:
        self._parameter = FakeParameter(megabytes)
        self._forward_pre_hooks: dict[int, Any] = {1: object()}
        self._forward_hooks: dict[int, Any] = {}

    def parameters(self) -> list[FakeParameter]:
        return [self._parameter]


class FakePipeline:
    """Stands for the diffusers pipeline: records its placement and calls the step callback."""

    def __init__(self, weights_mb: int = 8000) -> None:
        self.transformer: Any = FakeComponent(weights_mb)
        self.calls: list[dict[str, Any]] = []
        self.moves: list[str] = []
        self.hooks_removed = 0

    @property
    def components(self) -> dict[str, Any]:
        return {"transformer": self.transformer}

    def to(self, device: str) -> None:
        self.moves.append(device)

    def enable_model_cpu_offload(self) -> None:
        self.moves.append("offload")

    def enable_sequential_cpu_offload(self) -> None:
        self.moves.append("sequential")

    def remove_all_hooks(self) -> None:
        self.hooks_removed += 1

    def maybe_free_model_hooks(self) -> None:
        pass

    def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        for step in range(kwargs["num_inference_steps"]):
            kwargs["callback_on_step_end"](self, step, None, {})
        image = Image.new("RGBA", (kwargs["width"], kwargs["height"]), (200, 30, 30, 128))
        return type("Output", (), {"images": [image]})()


class FakeBackend:
    def __init__(self, pipeline: FakePipeline | None = None, free_vram_mb: int = 24000) -> None:
        self.pipeline = pipeline or FakePipeline()
        self.free = free_vram_mb
        self.opened: list[Path] = []
        self.cache_emptied = 0
        self.peak_resets = 0
        self.seeds: list[int] = []

    def open_pipeline(self, path: Path) -> FakePipeline:
        self.opened.append(path)
        return self.pipeline

    def free_vram_mb(self) -> int:
        return self.free

    def make_generator(self, seed: int) -> int:
        self.seeds.append(seed)
        return seed

    def inference_mode(self) -> Any:
        return threading.Lock()  # any context manager will do

    def empty_cache(self) -> None:
        self.cache_emptied += 1

    def reserved_mb(self) -> int:
        return 1234

    def reset_peak(self) -> None:
        self.peak_resets += 1

    def peak_reserved_mb(self) -> int:
        return 4321


@pytest.fixture
def backend() -> FakeBackend:
    return FakeBackend()


@pytest.fixture
def worker(backend: FakeBackend, tmp_path: Path) -> ImageWorker:
    return ImageWorker(backend=backend, find_weights=lambda job: tmp_path / "weights")


def make_job(tmp_path: Path, cancel: threading.Event | None = None) -> tuple[Job, list[Progress]]:
    seen: list[Progress] = []
    output = tmp_path / "jobs" / "j"
    output.mkdir(parents=True, exist_ok=True)
    return Job("j", tmp_path, output, cancel or threading.Event(), seen.append), seen
