"""Finding a model's files on disk, and downloading the ones that are missing.

A model is one or several repositories of the Hugging Face Hub, and a worker rarely wants every
file of a repository. A `Repo` names the repository, the files wanted and, when it matters, the
exact revision. `ensure` returns the folder of each repository once it is complete.

"Complete" means every wanted file is present with its expected size, never just "the folder
exists": a download that was interrupted, or made with another filter, leaves a snapshot that a
loader would only reject much later. The list of wanted files is saved after a successful
download, so that the next start can check completeness without any network access.

The SDK itself needs nothing beyond the standard library (ADR 0016). `huggingface_hub` is imported
inside `HubClient` only, when a download really starts: a worker that calls `ensure` lists it in
its own dependencies, and its manifest and unit tests still run without it.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import threading
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .errors import Cancelled, ModelMissing
from .job import Job
from .protocol import ModelFiles

POLL_SECONDS = 1.0

# The token the user entered in the interface, sent by the control plane with `config`. Without
# it the Hub library finds what the environment gives it (`HF_TOKEN`), as it always did. Never
# logged, never part of a message.
_token: str | None = None


def set_token(token: str | None) -> None:
    """Remember the token for the next calls to the Hub; None goes back to the environment."""
    global _token
    _token = token or None


def current_token() -> str | None:
    return _token


@dataclass(frozen=True)
class Repo:
    """A repository of the Hub and what is wanted from it.

    With neither `folders` nor `files`, every file is wanted. `revision` pins a commit: set it
    when the code is only known to work with that one, or when the repository holds code that is
    executed. `access_url` is where a person asks for access to a gated repository.
    """

    id: str  # "organisation/name"
    folders: tuple[str, ...] = ()  # wanted: every file whose path starts with one of these
    files: tuple[str, ...] = ()  # wanted: these exact paths
    revision: str | None = None
    access_url: str | None = None

    def wants(self, name: str) -> bool:
        if not self.folders and not self.files:
            return True
        return name in self.files or name.startswith(self.folders)


@dataclass(frozen=True)
class RepoFile:
    name: str  # path inside the repository, with `/`
    size: int


@dataclass(frozen=True)
class Listing:
    revision: str  # the commit the sizes belong to
    files: list[RepoFile]


class ModelUnavailable(Exception):
    """The files cannot be fetched and a person has to act: the message says what to do."""


class Hub(Protocol):
    """What the download needs from the Hugging Face Hub (replaced by a fake in the tests)."""

    def list_files(self, repo: Repo) -> Listing: ...

    def download(self, repo: Repo, name: str, revision: str) -> None:
        """Fetch one file into the cache; returns when it is complete."""


def select_files(repo: Repo, files: list[RepoFile]) -> list[RepoFile]:
    return sorted((f for f in files if repo.wants(f.name)), key=lambda f: f.name)


def hub_cache() -> Path:
    return Path(os.environ.get("HF_HOME", "~/.cache/huggingface")).expanduser() / "hub"


def repo_dir(repo: Repo) -> Path:
    return hub_cache() / ("models--" + repo.id.replace("/", "--"))


def snapshot_dir(repo: Repo, revision: str) -> Path:
    return repo_dir(repo) / "snapshots" / revision


def _wanted_key(repo: Repo) -> dict[str, list[str]]:
    return {"folders": list(repo.folders), "files": list(repo.files)}


def _legacy_record_path(repo: Repo) -> Path:
    """Where the record was when a repository had one record, whatever was wanted from it."""
    return hub_cache().parent / "glaise" / (repo.id.replace("/", "--") + ".json")


def _record_path(repo: Repo) -> Path:
    """One record per selection: two models may want different files of the same repository."""
    key = json.dumps(_wanted_key(repo), sort_keys=True).encode("utf-8")
    name = repo.id.replace("/", "--") + "--" + hashlib.sha256(key).hexdigest()[:12] + ".json"
    return hub_cache().parent / "glaise" / name


def _read_record(repo: Repo) -> Listing | None:
    """The saved list of wanted files, unless it was written for another selection or revision."""
    path = _record_path(repo)
    if not path.exists():
        path = _legacy_record_path(repo)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["wanted"] != _wanted_key(repo):
            return None
        if repo.revision is not None and data["revision"] != repo.revision:
            return None
        listing = Listing(data["revision"], [RepoFile(f["name"], f["size"]) for f in data["files"]])
        # A record written before the selection was checked may lack a wanted file or folder.
        return None if _absent(repo, listing) else listing
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_record(repo: Repo, revision: str, wanted: list[RepoFile]) -> None:
    path = _record_path(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "revision": revision,
        "wanted": _wanted_key(repo),
        "files": [{"name": f.name, "size": f.size} for f in wanted],
    }
    path.write_text(json.dumps(record), encoding="utf-8")


def missing_files(repo: Repo, revision: str, wanted: list[RepoFile]) -> list[RepoFile]:
    """The wanted files that are absent, or present with another size than expected."""
    root = snapshot_dir(repo, revision)
    missing = []
    for file in wanted:
        try:
            present = (root / file.name).stat().st_size == file.size  # follows the cache links
        except OSError:
            present = False
        if not present:
            missing.append(file)
    return missing


def find_local(repo: Repo) -> Path | None:
    """The complete snapshot, found without any network access, or None."""
    record = _read_record(repo)
    if record is None or missing_files(repo, record.revision, record.files):
        return None
    return snapshot_dir(repo, record.revision)


def model_files(model: str, repos: Sequence[Repo]) -> ModelFiles:
    """Summarise the managed cache without contacting the Hub.

    Only the files that the model wants are counted. Two models often read the same repository
    with different selections (a quantized variant keeps the encoder of the full model and brings
    its own transformer file): counting the whole folder would give each of them the size of both.
    """
    seen: set[tuple[int, int]] = set()
    size = 0
    for repo in repos:
        for path in _wanted_on_disk(repo):
            try:
                info = path.stat()  # follows the cache links to the blob
            except OSError:  # removed or renamed by a download while scanning
                continue
            key = (info.st_dev, info.st_ino)
            if stat.S_ISREG(info.st_mode) and key not in seen:
                seen.add(key)
                size += info.st_size
        size += _unfinished_in(repo_dir(repo) / "blobs")
    complete = bool(repos) and all(find_local(repo) is not None for repo in repos)
    state = "complete" if complete else ("partial" if size else "missing")
    disk_mb = min((size + 1024**2 - 1) // 1024**2, 2**32 - 1)
    return ModelFiles(model=model, state=state, disk_mb=disk_mb)


def disk_mb(repos: Sequence[Repo]) -> int:
    """Space the repositories' folders occupy, in mebibytes, each file counted once.

    This is what several models that share repositories occupy together: the sum of their
    `model_files` would count a shared file once per model.
    """
    seen: set[tuple[int, int]] = set()
    size = 0
    for folder in {repo_dir(repo) for repo in repos}:
        # Blobs include unfinished downloads. Snapshots can also contain real files, for
        # example on a file system without symlinks. Count targets and hard links only once.
        for directory, _, filenames in os.walk(folder):
            for name in filenames:
                try:
                    info = (Path(directory) / name).stat()
                except OSError:  # removed or renamed by a download while scanning
                    continue
                key = (info.st_dev, info.st_ino)
                if stat.S_ISREG(info.st_mode) and key not in seen:
                    seen.add(key)
                    size += info.st_size
    return min((size + 1024**2 - 1) // 1024**2, 2**32 - 1)


def _wanted_on_disk(repo: Repo) -> list[Path]:
    """The wanted files present in the repository's snapshots, one path for each name.

    A pinned revision is the only snapshot looked at. Otherwise a name found in several
    snapshots is counted once, from the newest one.
    """
    snapshots = repo_dir(repo) / "snapshots"
    if repo.revision is not None:
        folders = [snapshots / repo.revision]
    else:
        folders = sorted(
            (f for f in snapshots.glob("*") if f.is_dir()),
            key=lambda f: f.stat().st_mtime,
            reverse=True,
        )
    found: dict[str, Path] = {}
    for folder in folders:
        for directory, _, filenames in os.walk(folder):
            for filename in filenames:
                path = Path(directory) / filename
                name = path.relative_to(folder).as_posix()
                if repo.wants(name):
                    found.setdefault(name, path)
    return list(found.values())


def covered(repo: Repo, others: Sequence[Repo]) -> bool:
    """Whether every file `repo` wants is also wanted by one of `others`, from their selections.

    Only the selections are compared, nothing is read on disk: a folder is covered by a folder of
    another selection that contains it, an exact file by any selection that wants it.
    """
    others = [other for other in others if other.id == repo.id]
    if any(not other.folders and not other.files for other in others):
        return True
    if not repo.folders and not repo.files:
        return False
    folders_covered = all(
        any(folder.startswith(other.folders) for other in others if other.folders)
        for folder in repo.folders
    )
    return folders_covered and all(any(o.wants(name) for o in others) for name in repo.files)


def delete_own_files(repo: Repo, others: Sequence[Repo]) -> None:
    """Delete the files `repo` wants that none of `others` wants, then what nothing uses any more.

    `others` are the selections of the other installed models of the worker. In the Hub's layout a
    snapshot holds links to the content in the repository's `blobs` folder: a blob goes once no
    link leads to it, which also clears the blobs of a deletion that stopped half way. When no
    snapshot holds a file any more, the whole folder goes, with every record of the repository;
    otherwise only this selection's record goes. Only links are removed from the snapshots, never
    what they lead to, and a snapshot folder that is itself a link is not entered.
    """
    others = [other for other in others if other.id == repo.id]
    snapshots = repo_dir(repo) / "snapshots"
    for folder in _snapshot_folders(snapshots):
        for path in _snapshot_files(folder):
            name = path.relative_to(folder).as_posix()
            if repo.wants(name) and not any(other.wants(name) for other in others):
                path.unlink()
    remaining = [
        path for folder in _snapshot_folders(snapshots) for path in _snapshot_files(folder)
    ]
    if not remaining:
        delete_repos([repo])
        return
    _remove_unlinked_blobs(repo_dir(repo) / "blobs", remaining)
    _remove_empty_folders(snapshots)
    _record_path(repo).unlink(missing_ok=True)
    legacy = _legacy_record_path(repo)
    with suppress(OSError, ValueError, KeyError, TypeError):
        if json.loads(legacy.read_text(encoding="utf-8"))["wanted"] == _wanted_key(repo):
            legacy.unlink()


def _snapshot_folders(snapshots: Path) -> list[Path]:
    return [f for f in snapshots.glob("*") if f.is_dir() and not f.is_symlink()]


def _snapshot_files(folder: Path) -> list[Path]:
    """Every file of one snapshot: links to blobs, or real files on a system without links."""
    return [Path(d) / name for d, _, names in os.walk(folder) for name in names]


def _remove_unlinked_blobs(blobs: Path, remaining: Sequence[Path]) -> None:
    """Remove the blobs no remaining link leads to. Unfinished downloads stay: they resume."""
    if not blobs.is_dir() or blobs.is_symlink():
        return
    linked = {path.resolve() for path in remaining if path.is_symlink()}
    for blob in blobs.iterdir():
        if blob.name.endswith(".incomplete") or blob.is_symlink() or not blob.is_file():
            continue
        if blob.resolve() not in linked:
            blob.unlink(missing_ok=True)


def _remove_empty_folders(root: Path) -> None:
    for directory, _, _ in sorted(os.walk(root), key=lambda entry: -len(entry[0])):
        with suppress(OSError):  # not empty
            Path(directory).rmdir()


def delete_repos(repos: Sequence[Repo]) -> None:
    """Remove repository folders and the corresponding saved completeness records."""
    for repo in repos:
        with suppress(FileNotFoundError):
            shutil.rmtree(repo_dir(repo))
        prefix = repo.id.replace("/", "--")
        for record in (hub_cache().parent / "glaise").glob(prefix + "*.json"):
            if record.name == prefix + ".json" or record.name.startswith(prefix + "--"):
                record.unlink(missing_ok=True)


def _bytes_on_disk(repo: Repo, revision: str, wanted: list[RepoFile]) -> int:
    """Finished wanted files, plus what unfinished downloads have written so far."""
    absent = missing_files(repo, revision, wanted)
    done = sum(f.size for f in wanted if f not in absent)
    return done + _unfinished_bytes(repo)


def _unfinished_bytes(repo: Repo) -> int:
    """Bytes written so far by downloads that are still running.

    The Hub library writes a file as `<name>.incomplete` and renames it when it is whole. Small
    files go to the repository's own `blobs` folder; large ones go to a store shared by every
    repository (`hub/blobs`, in sub-folders), which is why both are searched, in depth. The
    shared store may hold another worker's download at the same moment: the caller caps the
    total, so the worst case is a bar that runs ahead for a while.
    """
    return _unfinished_in(repo_dir(repo) / "blobs") + _unfinished_in(hub_cache() / "blobs")


def _unfinished_in(folder: Path) -> int:
    """Bytes written so far by the unfinished downloads under one folder."""
    total = 0
    if not folder.is_dir():
        return total
    for entry in folder.rglob("*.incomplete"):
        try:
            # Allocated blocks, not the apparent size: a file may be created at its full
            # length before any byte of it has arrived.
            total += min(entry.stat().st_blocks * 512, entry.stat().st_size)
        except OSError:  # renamed between the listing and the reading: it is finished
            continue
    return total


@dataclass
class _Pending:
    """A repository that is not complete on disk, with what the Hub says it should hold.

    `index` is its place in the list that was asked for: the same repository may be there twice,
    with two selections of its files.
    """

    index: int
    repo: Repo
    revision: str
    wanted: list[RepoFile]

    def expected(self) -> int:
        return sum(f.size for f in self.wanted)

    def on_disk(self) -> int:
        return min(_bytes_on_disk(self.repo, self.revision, self.wanted), self.expected())


def ensure(
    job: Job, repos: Sequence[Repo], hub: Hub | None = None, download: bool = True
) -> list[Path]:
    """Return the folder of each repository, in order, downloading what is missing first.

    With `download` false nothing is fetched: when a repository is incomplete, `ModelMissing` is
    raised before the network is touched. It is how a task whose model a person must agree to
    (ADR 0021) passes its `download` parameter on.

    Nothing touches the network when every repository is complete. Otherwise progress is the
    share of the expected bytes that are on disk, over all the incomplete repositories, measured
    about once a second. A cancellation is honoured between files: a file that has started is
    finished (it is kept, and the next attempt resumes after it).

    Repositories that a person may have to unlock (those with an `access_url`) are fetched
    first: the Hub lists the files of a gated repository to anyone and only refuses to hand them
    over, so the refusal must come before gigabytes of the others, not after.
    """
    # By place in `repos`, not by repository: two selections of one repository are two entries,
    # and one being complete says nothing of the other.
    found = [find_local(repo) for repo in repos]
    incomplete = [index for index, path in enumerate(found) if path is None]
    if incomplete and not download:
        names = ", ".join(repos[index].id for index in incomplete)
        raise ModelMissing(
            f"The files of {names} are not on this machine. "
            "Start the task again with `download` set to true to fetch them."
        )
    if incomplete:
        hub = hub or HubClient()
        job.progress("downloading", "Looking for the model's files", fraction=0.0)
        pending = []
        for index in incomplete:
            repo = repos[index]
            listing = hub.list_files(repo)
            job.check()  # a cancellation asked while listing wins over what the listing says
            _refuse_absent(repo, listing)
            wanted = select_files(repo, listing.files)
            pending.append(_Pending(index, repo, listing.revision, wanted))
        expected = sum(p.expected() for p in pending) or 1
        pending.sort(key=lambda p: p.repo.access_url is None)  # stable: gated ones first

        def report() -> None:
            done = sum(p.on_disk() for p in pending)
            label = f"Downloading the model ({done / 1e9:.1f} / {expected / 1e9:.1f} GB)"
            job.progress("downloading", label, fraction=done / expected)

        for p in pending:
            try:
                for file in missing_files(p.repo, p.revision, p.wanted):
                    job.check()
                    _download_with_progress(hub, p.repo, file.name, p.revision, report)
            except Cancelled:
                # Cancelled as the last file ended: the repository is complete, so record it
                # and an offline retry finds it instead of asking for a download.
                if not missing_files(p.repo, p.revision, p.wanted):
                    _write_record(p.repo, p.revision, p.wanted)
                raise
            _write_record(p.repo, p.revision, p.wanted)
            found[p.index] = snapshot_dir(p.repo, p.revision)
        report()
    return [path for path in found if path is not None]


def _refuse_absent(repo: Repo, listing: Listing) -> None:
    """Refuse a selection the repository does not hold: what is not fetched would count as done.

    An exact file that is not listed, or a folder with no file in it, was renamed or removed
    upstream (most repositories are not pinned). Without this check the record would say the
    model is complete and its loader would fail later, deep inside the library that reads it.
    """
    absent = _absent(repo, listing)
    if absent:
        raise ModelUnavailable(
            f"{repo.id} at revision {listing.revision} does not hold {', '.join(absent)}: the "
            "repository changed since this version of the application was written, which needs "
            "an update to read it."
        )


def _absent(repo: Repo, listing: Listing) -> list[str]:
    """What the selection wants that the listing does not hold: exact files, then empty folders."""
    names = {file.name for file in listing.files}
    absent = [name for name in repo.files if name not in names]
    absent += [
        f"{folder} (no file)"
        for folder in repo.folders
        if not any(name.startswith(folder) for name in names)
    ]
    return absent


def _download_with_progress(
    hub: Hub, repo: Repo, name: str, revision: str, report: Callable[[], None]
) -> None:
    errors: list[BaseException] = []

    def fetch() -> None:
        try:
            hub.download(repo, name, revision)
        except BaseException as error:  # handed back to the job thread
            errors.append(error)

    thread = threading.Thread(target=fetch, name="glaise-download", daemon=True)
    thread.start()
    cancelled = False
    # Report at least once after the file is done, even when it was done before the first look:
    # a small file can finish before this thread runs again, and its bytes must still be counted.
    finished = False
    while not finished:
        thread.join(POLL_SECONDS)
        finished = not thread.is_alive()
        try:
            report()
        except Cancelled:
            # The file in progress cannot be stopped half-way: wait for it, then stop.
            cancelled = True
            thread.join()
            finished = True
    if errors:
        raise errors[0]
    if cancelled:
        raise Cancelled


class HubClient:
    """The real Hub, through `huggingface_hub` (imported here, when first needed)."""

    def list_files(self, repo: Repo) -> Listing:
        from huggingface_hub import HfApi

        with _explained(repo):
            info = HfApi(token=current_token()).model_info(
                repo.id, revision=repo.revision, files_metadata=True
            )
        files = [RepoFile(s.rfilename, s.size or 0) for s in info.siblings or []]
        return Listing(info.sha or repo.revision or "main", files)

    def download(self, repo: Repo, name: str, revision: str) -> None:
        from huggingface_hub import hf_hub_download

        with _explained(repo):
            hf_hub_download(
                repo.id, name, revision=revision, cache_dir=hub_cache(), token=current_token()
            )


class _explained:
    """Turn the Hub's refusal of a gated repository into a message that says what to do."""

    def __init__(self, repo: Repo) -> None:
        self.repo = repo

    def __enter__(self) -> None:
        return None

    def __exit__(self, _kind: object, error: BaseException | None, _trace: object) -> None:
        if error is None:
            return
        from huggingface_hub.errors import GatedRepoError

        if isinstance(error, GatedRepoError):
            where = self.repo.access_url or f"https://huggingface.co/{self.repo.id}"
            raise ModelUnavailable(
                f"{self.repo.id} is only given to accounts that accepted its licence. Ask for "
                f"access at {where}, then give the application a Hugging Face token of that "
                "account (in the Models window, or as HF_TOKEN) and try again."
            ) from error
