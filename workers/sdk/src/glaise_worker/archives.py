"""A model's files that come from an address of their own instead of the Hugging Face Hub.

Most models are repositories of the Hub (`weights.py`). A few things a worker downloads are not:
a compiled extension that may not be in the published image, nvdiffrast for one (ADR 0057), is
one zip archive (a wheel) published elsewhere. An `Archive` names that file, where it is and its
SHA-256; `ensure` downloads it, checks it and unpacks it into a folder of its own in the models
volume, where the worker finds it again without any network access.

The SHA-256 is the whole of the trust: a file that does not match is deleted before any byte of
it is unpacked, whatever the address. An address can therefore be anything `urllib` reads,
`file://` included: the tests use one, and a person can give a worker a file they built
themselves, with its own SHA-256.

Below `archives_root()`, for an archive named `<name>`:

    <name>/                       the unpacked archive, once it is complete
    <name>/.glaise-archive.json   the SHA-256 it was unpacked from: the mark of completeness
    <name>.download               the archive while it arrives; kept after a cancellation or a
                                  broken connection, so that the next attempt resumes it
    <name>.unpacking/             the archive while it is unpacked; never read

Standard library only, like the rest of the SDK (ADR 0016).
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import shutil
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from .errors import ModelMissing
from .job import Job
from .protocol import ModelFiles
from .weights import ModelUnavailable, hub_cache

# Read and written in pieces of this size: the progress moves, and a cancellation is honoured,
# between two of them.
CHUNK = 1 << 20
# Seconds a connection may stay silent before the download gives up (it resumes next time).
TIMEOUT = 60
MARK = ".glaise-archive.json"


@dataclass(frozen=True)
class Archive:
    """A zip archive at `url`, which must have the SHA-256 `sha256` (hexadecimal).

    `name` is its folder in the models volume: unique among the archives of every worker that
    shares the volume. `size`, in bytes, makes the progress bar exact before the server says it.
    """

    name: str
    url: str
    sha256: str
    size: int | None = None


def archives_root() -> Path:
    """Beside the SDK's records of the Hub's downloads, in the models volume."""
    return hub_cache().parent / "glaise" / "archives"


def folder(archive: Archive) -> Path:
    return archives_root() / archive.name


def _download_path(archive: Archive) -> Path:
    return archives_root() / f"{archive.name}.download"


def _staging(archive: Archive) -> Path:
    return archives_root() / f"{archive.name}.unpacking"


def find_local(archive: Archive) -> Path | None:
    """The unpacked folder, if it was unpacked from a file with the expected SHA-256."""
    target = folder(archive)
    try:
        mark = json.loads((target / MARK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(mark, dict) or mark.get("sha256") != archive.sha256.lower():
        return None
    return target


def model_files(model: str, archives: Sequence[Archive]) -> ModelFiles:
    """What a model's archives occupy, without any network access.

    A folder unpacked from another file (an earlier version, before an update of the worker)
    does not count for the model, as an older snapshot of a pinned repository does not: the next
    download replaces it. `disk_mb` still counts it.
    """
    size = 0
    for archive in archives:
        if (found := find_local(archive)) is not None:
            size += _size(found)
        size += _size(_download_path(archive))
    complete = bool(archives) and all(find_local(archive) is not None for archive in archives)
    state = "complete" if complete else ("partial" if size else "missing")
    return ModelFiles(model=model, state=state, disk_mb=_mebibytes(size))


def disk_mb(archives: Sequence[Archive]) -> int:
    """Everything the archives occupy, in mebibytes: folders of any version, unfinished files."""
    total = 0
    for archive in {archive.name: archive for archive in archives}.values():
        total += _size(folder(archive)) + _size(_download_path(archive)) + _size(_staging(archive))
    return _mebibytes(total)


def delete(archives: Sequence[Archive]) -> None:
    """Remove the archives' folders and whatever a download left behind."""
    for archive in archives:
        for path in (folder(archive), _staging(archive)):
            shutil.rmtree(path, ignore_errors=True)
        _download_path(archive).unlink(missing_ok=True)


def ensure(job: Job, archives: Sequence[Archive], download: bool = True) -> list[Path]:
    """Return the folder of each archive, in order, downloading and unpacking what is missing.

    Nothing touches the network when every archive is unpacked. With `download` false, a missing
    archive raises `ModelMissing` instead. Progress is the share of the bytes received over the
    archives that are missing; a cancellation is honoured between two pieces, and what arrived
    stays on disk for the next attempt.
    """
    missing = [archive for archive in archives if find_local(archive) is None]
    if missing and not download:
        names = ", ".join(archive.name for archive in missing)
        raise ModelMissing(
            f"The files of {names} are not on this machine. Download them from the Models window."
        )
    if missing:
        job.progress("downloading", "Downloading the model", fraction=0.0)
        # Each archive's share of the bar: its size when every size is known, equal otherwise.
        sizes = [archive.size for archive in missing]
        parts = (
            [float(size) for size in sizes if size is not None]
            if all(size is not None for size in sizes)
            else [1.0] * len(missing)
        )
        total = sum(parts) or 1.0
        before = 0.0
        for archive, weight in zip(missing, parts, strict=True):

            def report(
                received: int, expected: int | None, start: float = before, weight: float = weight
            ) -> None:
                share = min(received / expected, 1.0) if expected else 0.0
                megabytes = f"{received / 1e6:.0f}"
                if expected:
                    megabytes += f" / {expected / 1e6:.0f}"
                job.progress(
                    "downloading",
                    f"Downloading the model ({megabytes} MB)",
                    fraction=(start + share * weight) / total,
                )

            _fetch(job, archive, report)
            _check(archive)
            _unpack(archive)
            before += weight
        job.progress("downloading", "Model downloaded", fraction=1.0)
    return [folder(archive) for archive in archives]


def _fetch(job: Job, archive: Archive, report: Callable[[int, int | None], None]) -> None:
    """Bring the archive to `<name>.download`, resuming what an earlier attempt received."""
    path = _download_path(archive)
    path.parent.mkdir(parents=True, exist_ok=True)
    received = _size(path)
    if archive.size is not None and received >= archive.size:
        if received > archive.size:  # not the expected file: start again
            path.unlink()
            received = 0
        else:
            return  # complete: the SHA-256 decides whether it is the right one
    headers = {"User-Agent": "glaise-worker"}
    if received:
        headers["Range"] = f"bytes={received}-"
    request = urllib.request.Request(_address(archive.url), headers=headers)
    try:
        response = urllib.request.urlopen(request, timeout=TIMEOUT)
    except urllib.error.HTTPError as error:
        if error.code == 416 and received:  # nothing after what is here: the file is whole
            return
        raise ModelUnavailable(
            f"{archive.url} answered {error.code} {error.reason}: the file is not there. "
            "Check the address, or update the application."
        ) from error
    except (urllib.error.URLError, OSError) as error:
        reason = getattr(error, "reason", error)
        raise ModelUnavailable(
            f"{archive.url} cannot be read ({reason}). Check the address and the connection, "
            "then try again: what was received is kept."
        ) from error
    with response:
        # A server that ignores the range (and any `file://` address) sends the whole file.
        resumed = bool(received) and getattr(response, "status", None) == 206
        if not resumed:
            received = 0
        # The end of the file by this answer itself, else by the archive's declaration: what the
        # server says it sends is what tells a whole transfer from one cut short.
        announced = _announced(response, received)
        whole = announced if announced is not None else archive.size
        expected = archive.size if archive.size is not None else announced
        report(received, expected)
        with path.open("ab" if resumed else "wb") as out:
            while True:
                try:
                    chunk = response.read(CHUNK)
                except (OSError, http.client.HTTPException) as error:
                    raise _cut_short(archive, received, whole, str(error)) from error
                if not chunk:
                    break
                out.write(chunk)
                received += len(chunk)
                if archive.size is not None and received > archive.size:
                    out.close()
                    path.unlink()
                    raise ModelUnavailable(
                        f"{archive.url} sends more than the {archive.size} bytes expected: "
                        "it is not the file this version of the worker was written for."
                    )
                report(received, expected)  # raises `Cancelled` when asked to
        # A connection that closes early ends the reading like the end of the file does.
        if whole is not None and received < whole:
            raise _cut_short(archive, received, whole, "the connection closed")


def _announced(response: Any, received: int) -> int | None:
    """The size of the whole file by the headers of this answer, None when they do not say.

    `received` is what was on disk before a resumed answer, 0 otherwise: a `Content-Length` counts
    the bytes of the answer only. An answer in chunks has none, and a resumed one then still
    says the total in its `Content-Range` ("bytes 300-999/1000").
    """
    length = response.headers.get("Content-Length")
    if length is not None and length.isdigit():
        return received + int(length)
    total = (response.headers.get("Content-Range") or "").rpartition("/")[2]
    return int(total) if total.isdigit() else None


def _cut_short(archive: Archive, received: int, whole: int | None, reason: str) -> ModelUnavailable:
    """What to say when the transfer stops before its end. The partial file is left in place."""
    of = "" if whole is None else f" of {whole}"
    return ModelUnavailable(
        f"The download of {archive.url} stopped after {received}{of} bytes ({reason}). "
        "Try again: what was received is kept, and a server that can resume sends only the rest."
    )


def _address(url: str) -> str:
    """An absolute path is read as a local file; anything else goes to `urllib` as it is."""
    return Path(url).as_uri() if url.startswith("/") else url


def _check(archive: Archive) -> None:
    """Delete the downloaded file unless its SHA-256 is the expected one."""
    path = _download_path(archive)
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while block := source.read(CHUNK):
            digest.update(block)
    if digest.hexdigest() != archive.sha256.lower():
        path.unlink()
        raise ModelUnavailable(
            f"The file at {archive.url} is not the one this version of the worker expects: its "
            "SHA-256 differs. It was deleted, and nothing of it was used."
        )


def _unpack(archive: Archive) -> None:
    """Unpack the checked archive into its folder, replacing an older version at the last step."""
    path, staging, target = _download_path(archive), _staging(archive), folder(archive)
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        with zipfile.ZipFile(path) as content:
            for member in content.infolist():
                name = PurePosixPath(member.filename)
                if name.is_absolute() or ".." in name.parts or "\\" in member.filename:
                    raise ModelUnavailable(
                        f"{archive.url} holds {member.filename!r}, a path outside its folder."
                    )
            content.extractall(staging)
    except zipfile.BadZipFile as error:
        shutil.rmtree(staging, ignore_errors=True)
        raise ModelUnavailable(f"{archive.url} is not a zip archive.") from error
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    mark = {"sha256": archive.sha256.lower(), "url": archive.url}
    (staging / MARK).write_text(json.dumps(mark), encoding="utf-8")
    shutil.rmtree(target, ignore_errors=True)
    staging.rename(target)
    path.unlink()


def _size(path: Path) -> int:
    """Bytes of a file, or of every file below a folder; 0 for what does not exist."""
    if path.is_file():
        return path.stat().st_size
    total = 0
    for directory, _, names in os.walk(path):
        for name in names:
            try:
                total += (Path(directory) / name).stat().st_size
            except OSError:  # removed while counting
                continue
    return total


def _mebibytes(size: int) -> int:
    return min((size + 1024**2 - 1) // 1024**2, 2**32 - 1)
