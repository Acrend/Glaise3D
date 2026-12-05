"""The synthetic pieces, written once per test session into a data directory, and jobs on it."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
import synthetic

from glaise_worker import Job
from glaise_worker.protocol import Progress


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("data")


@pytest.fixture(scope="session")
def files(data_dir: Path) -> dict[str, Path]:
    """Every synthetic file, under `pieces/` in the data directory."""
    return synthetic.write_scenario(data_dir / "pieces")


def make_job(data_dir: Path, name: str = "j") -> tuple[Job, list[Progress]]:
    seen: list[Progress] = []
    output = data_dir / "jobs" / name
    output.mkdir(parents=True, exist_ok=True)
    return Job(name, data_dir, output, threading.Event(), seen.append), seen


def relative(files: dict[str, Path], name: str, data_dir: Path) -> str:
    """A file's path as a parameter names it: relative to the data directory."""
    return files[name].relative_to(data_dir).as_posix()
