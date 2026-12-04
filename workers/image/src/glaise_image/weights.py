"""Finding the model's files on disk, and downloading the ones that are missing.

Only the files of the diffusers layout are wanted. The repository also holds a 7.75 GB single-file
copy of the transformer at its root, which this worker never reads.

"Complete" means every wanted file is present with its expected size, never just "the folder
exists": a download that was interrupted, or made with another filter, leaves a snapshot that
`from_pretrained` would only reject much later. The list of wanted files is saved after a
successful download so that the next start can check completeness without any network access.

`huggingface_hub` is imported inside `HubClient` only: the manifest of the worker and the unit
tests must not need it (see `worker.py`).
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from glaise_worker import Cancelled, Job

REPO = "black-forest-labs/FLUX.2-klein-4B"
WANTED_FOLDERS = ("scheduler/", "text_encoder/", "tokenizer/", "transformer/", "vae/")
WANTED_FILES = ("model_index.json",)
POLL_SECONDS = 1.0


@dataclass(frozen=True)
class RepoFile:
    name: str  # path inside the repository, with `/`
    size: int


@dataclass(frozen=True)
class Listing:
    revision: str  # the commit the sizes belong to
    files: list[RepoFile]


class Hub(Protocol):
    """What the download needs from the Hugging Face Hub (replaced by a fake in the tests)."""

    def list_files(self) -> Listing: ...

    def download(self, name: str, revision: str) -> None:
        """Fetch one file into the cache; returns when it is complete."""


def is_wanted(name: str) -> bool:
    return name in WANTED_FILES or name.startswith(WANTED_FOLDERS)


def select_files(files: list[RepoFile]) -> list[RepoFile]:
    return sorted((f for f in files if is_wanted(f.name)), key=lambda f: f.name)


def hub_cache() -> Path:
    return Path(os.environ.get("HF_HOME", "~/.cache/huggingface")).expanduser() / "hub"


def repo_dir() -> Path:
    return hub_cache() / ("models--" + REPO.replace("/", "--"))


def _record_path() -> Path:
    return hub_cache().parent / "glaise" / (REPO.replace("/", "--") + ".json")


def _read_record() -> Listing | None:
    try:
        data = json.loads(_record_path().read_text(encoding="utf-8"))
        return Listing(data["revision"], [RepoFile(f["name"], f["size"]) for f in data["files"]])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_record(listing: Listing, wanted: list[RepoFile]) -> None:
    path = _record_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    files = [{"name": f.name, "size": f.size} for f in wanted]
    path.write_text(json.dumps({"revision": listing.revision, "files": files}), encoding="utf-8")


def snapshot_dir(revision: str) -> Path:
    return repo_dir() / "snapshots" / revision


def missing_files(revision: str, wanted: list[RepoFile]) -> list[RepoFile]:
    """The wanted files that are absent, or present with another size than expected."""
    root = snapshot_dir(revision)
    missing = []
    for file in wanted:
        try:
            present = (root / file.name).stat().st_size == file.size  # follows the cache links
        except OSError:
            present = False
        if not present:
            missing.append(file)
    return missing


def find_local() -> Path | None:
    """The complete snapshot, found without any network access, or None."""
    record = _read_record()
    if record is None or missing_files(record.revision, record.files):
        return None
    return snapshot_dir(record.revision)


def _bytes_on_disk(revision: str, wanted: list[RepoFile]) -> int:
    """Finished wanted files, plus what unfinished downloads have written so far."""
    absent = missing_files(revision, wanted)
    done = sum(f.size for f in wanted if f not in absent)
    blobs = repo_dir() / "blobs"
    partial = 0
    if blobs.is_dir():
        for entry in blobs.iterdir():
            if entry.name.endswith(".incomplete"):
                partial += entry.stat().st_size
    return done + partial


def ensure_weights(job: Job, hub: Hub | None = None) -> Path:
    """Return the folder of the complete model, downloading what is missing first.

    Progress is the share of the bytes expected that are on disk, measured about once a second.
    A cancellation is honoured between files: a file that has started is finished (it is kept,
    and the next attempt resumes after it).
    """
    local = find_local()
    if local is not None:
        return local

    hub = hub or HubClient()
    job.progress("downloading", "Looking for the model's files", fraction=0.0)
    listing = hub.list_files()
    wanted = select_files(listing.files)
    expected = sum(f.size for f in wanted) or 1

    def report() -> None:
        done = min(_bytes_on_disk(listing.revision, wanted), expected)
        label = f"Downloading the model ({done / 1e9:.1f} / {expected / 1e9:.1f} GB)"
        job.progress("downloading", label, fraction=done / expected)

    for file in missing_files(listing.revision, wanted):
        job.check()
        _download_with_progress(hub, file.name, listing.revision, report)
    report()
    _write_record(listing, wanted)
    return snapshot_dir(listing.revision)


def _download_with_progress(
    hub: Hub, name: str, revision: str, report: Callable[[], None], poll: float = POLL_SECONDS
) -> None:
    errors: list[BaseException] = []

    def fetch() -> None:
        try:
            hub.download(name, revision)
        except BaseException as error:  # handed back to the job thread
            errors.append(error)

    thread = threading.Thread(target=fetch, name="glaise-download", daemon=True)
    thread.start()
    cancelled = False
    while thread.is_alive():
        thread.join(poll)
        try:
            report()
        except Cancelled:
            # The file in progress cannot be stopped half-way: wait for it, then stop.
            cancelled = True
            thread.join()
    if errors:
        raise errors[0]
    if cancelled:
        raise Cancelled


class HubClient:
    """The real Hub, through `huggingface_hub` (imported here, when first needed)."""

    def list_files(self) -> Listing:
        from huggingface_hub import HfApi

        info = HfApi().model_info(REPO, files_metadata=True)
        files = [RepoFile(s.rfilename, s.size or 0) for s in info.siblings or []]
        return Listing(info.sha or "main", files)

    def download(self, name: str, revision: str) -> None:
        from huggingface_hub import hf_hub_download

        hf_hub_download(REPO, name, revision=revision, cache_dir=hub_cache())
