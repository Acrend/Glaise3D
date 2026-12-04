"""File selection, completeness and the download loop, with a fake Hub and a temporary cache."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from conftest import make_job

from glaise_image import weights
from glaise_image.weights import Listing, RepoFile
from glaise_worker import Cancelled

REVISION = "abc123"
REPOSITORY = [
    RepoFile("model_index.json", 10),
    RepoFile("README.md", 5),
    RepoFile("flux-2-klein-4b.safetensors", 7_750_000_000),  # the single-file copy: not wanted
    RepoFile("scheduler/scheduler_config.json", 20),
    RepoFile("text_encoder/model-00001-of-00002.safetensors", 400),
    RepoFile("tokenizer/tokenizer.json", 30),
    RepoFile("transformer/diffusion_pytorch_model.safetensors", 600),
    RepoFile("vae/config.json", 40),
    RepoFile("assets/teapot.png", 99),
]


def test_only_the_diffusers_layout_is_wanted():
    names = [f.name for f in weights.select_files(REPOSITORY)]
    assert names == [
        "model_index.json",
        "scheduler/scheduler_config.json",
        "text_encoder/model-00001-of-00002.safetensors",
        "tokenizer/tokenizer.json",
        "transformer/diffusion_pytorch_model.safetensors",
        "vae/config.json",
    ]


class FakeHub:
    """Writes files where the real cache would, one at a time, and can cancel after a file."""

    def __init__(self, cache: Path, on_file=None) -> None:
        self.cache = cache
        self.downloaded: list[str] = []
        self.on_file = on_file
        self.sizes = {f.name: f.size for f in REPOSITORY}

    def list_files(self) -> Listing:
        return Listing(REVISION, REPOSITORY)

    def download(self, name: str, revision: str) -> None:
        target = weights.snapshot_dir(revision) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x" * self.sizes[name])
        self.downloaded.append(name)
        if self.on_file:
            self.on_file(name)


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
    monkeypatch.setattr(weights, "POLL_SECONDS", 0.01)
    return tmp_path / "hf"


def test_nothing_is_found_locally_in_an_empty_cache():
    assert weights.find_local() is None


def test_a_full_download_is_found_again_without_the_network(tmp_path, cache):
    job, seen = make_job(tmp_path)
    hub = FakeHub(cache)
    path = weights.ensure_weights(job, hub)
    assert path == weights.snapshot_dir(REVISION)
    assert len(hub.downloaded) == 6 and "README.md" not in hub.downloaded
    assert seen[-1].fraction == 1.0 and "Downloading the model" in seen[-1].label

    second = FakeHub(cache)
    second.list_files = lambda: pytest.fail("the network was used")
    assert weights.ensure_weights(job, second) == path


def test_a_snapshot_without_model_index_is_incomplete_and_only_that_file_is_fetched(
    tmp_path, cache
):
    job, _ = make_job(tmp_path)
    weights.ensure_weights(job, FakeHub(cache))
    (weights.snapshot_dir(REVISION) / "model_index.json").unlink()
    assert weights.find_local() is None  # the folder exists, the model is not complete

    hub = FakeHub(cache)
    weights.ensure_weights(job, hub)
    assert hub.downloaded == ["model_index.json"]
    assert weights.find_local() is not None


def test_a_file_with_the_wrong_size_counts_as_missing(tmp_path, cache):
    job, _ = make_job(tmp_path)
    weights.ensure_weights(job, FakeHub(cache))
    (weights.snapshot_dir(REVISION) / "vae/config.json").write_bytes(b"cut")
    assert weights.find_local() is None


def test_cancellation_is_honoured_between_files(tmp_path, cache):
    cancel = threading.Event()
    job, _ = make_job(tmp_path, cancel)
    hub = FakeHub(cache, on_file=lambda name: cancel.set())  # asked to stop during file one
    with pytest.raises(Cancelled):
        weights.ensure_weights(job, hub)
    assert len(hub.downloaded) == 1  # the file in progress finished, the next did not start
    assert weights.find_local() is None


def test_a_failed_download_surfaces_its_error(tmp_path, cache):
    class Broken(FakeHub):
        def download(self, name, revision):
            raise ConnectionError("offline")

    with pytest.raises(ConnectionError):
        weights.ensure_weights(make_job(tmp_path)[0], Broken(cache))
