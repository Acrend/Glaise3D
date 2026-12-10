"""Install, check and remove an engine, in a folder of its own under the engines folder.

Below the engines folder:

    .uv-cache/               uv's cache. Environments are hard links into it, so a package that
                             several engines use (PyTorch for one) is stored once
    .python/                 the Python versions uv downloads
    .downloads/              files while they arrive and are checked
    <worker>/                one engine:
        <environment>/       its Python environments (`venv` for the worker itself)
        code/, llama/, ...   the files of its recipe
        launch.json          how the control plane starts the worker (paths with placeholders)
        locks/               copies of the lock files it was installed from
        installed.json       written last: the mark of an engine that is complete
        failed.json          what stopped the last installation, if one failed

What happens is told on the standard output, one JSON object per line, for the control plane to
show: `{"step": 2, "steps": 5, "label": "..."}` when a step starts, `{"done": true}` at the end,
`{"error": "..."}` when it fails.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import asdict
from pathlib import Path, PurePosixPath

from .recipes import RECIPES, Archive, Environment, File, Recipe

INSTALLED = "installed.json"
FAILED = "failed.json"
LAUNCH = "launch.json"
# Where each release publishes the parts of the engines built for it (ADR 0063).
RELEASES = "https://github.com/Acrend/Glaise3D/releases/download/{version}/"

Report = Callable[[dict], None]


class InstallError(RuntimeError):
    """An installation that cannot go on; the message is for the person who asked for it."""


def report_to_stdout(event: dict) -> None:
    print(json.dumps(event), flush=True)


def state(engines: Path, workers: Path, worker: str) -> dict:
    """What the control plane shows of an engine: absent, installed, outdated or failed."""
    folder = engines / worker
    recipe = RECIPES[worker]
    if (folder / INSTALLED).is_file():
        current = all(
            _same(folder / "locks" / environment.project / "uv.lock", _lock(workers, environment))
            for environment in recipe.environments
        )
        return {"state": "installed" if current else "outdated", "bytes": _size(folder)}
    if (folder / FAILED).is_file():
        failed = json.loads((folder / FAILED).read_text())
        return {"state": "failed", "error": failed.get("error", ""), "bytes": _size(folder)}
    return {"state": "absent", "bytes": _size(folder) if folder.exists() else 0}


def install(
    worker: str,
    engines: Path,
    workers: Path,
    *,
    version: str,
    uv: str = "uv",
    parts: str | None = None,
    report: Report = report_to_stdout,
) -> None:
    """Install (or bring up to date) the engine of `worker`. Safe to run again after a failure."""
    recipe = RECIPES[worker]
    folder = engines / worker
    folder.mkdir(parents=True, exist_ok=True)
    (folder / INSTALLED).unlink(missing_ok=True)
    (folder / FAILED).unlink(missing_ok=True)
    steps = _steps(recipe, engines, workers, version=version, uv=uv, parts=parts)
    try:
        for number, (label, run) in enumerate(steps, start=1):
            report({"step": number, "steps": len(steps), "label": label})
            run()
    except Exception as error:
        (folder / FAILED).write_text(json.dumps({"error": str(error)}))
        report({"error": str(error)})
        raise
    (folder / INSTALLED).write_text(
        json.dumps({"worker": worker, "version": version, "at": int(time.time())})
    )
    report({"done": True})


def remove(worker: str, engines: Path, uv: str = "uv") -> None:
    """Delete an engine. Its packages leave the disk once no other engine links to them."""
    shutil.rmtree(engines / worker, ignore_errors=True)
    remaining = [name for name in RECIPES if (engines / name).exists()]
    if not remaining:
        # Nothing links to the cache any more: all of it is space to give back.
        for leftover in (".uv-cache", ".python", ".downloads"):
            shutil.rmtree(engines / leftover, ignore_errors=True)
    elif (engines / ".uv-cache").exists():
        _run([uv, "cache", "prune"], _uv_env(engines))


# ─── The steps of a recipe ──────────────────────────────────────────────────────────────────────


def _steps(
    recipe: Recipe, engines: Path, workers: Path, *, version: str, uv: str, parts: str | None
) -> list[tuple[str, Callable[[], None]]]:
    folder = engines / recipe.worker
    steps: list[tuple[str, Callable[[], None]]] = []
    for environment in recipe.environments:
        steps.append(
            (
                f"Python packages of {environment.project}",
                lambda e=environment: _sync(e, folder, engines, workers, uv),
            )
        )
        for wheel in environment.wheels:
            steps.append(
                (
                    f"{_name(wheel)} into {environment.folder}",
                    lambda e=environment, w=wheel: _wheel(e, w, folder, engines, uv),
                )
            )
    for archive in recipe.archives:
        steps.append((_name(archive.file), lambda a=archive: _unpack_archive(a, folder, engines)))
    if recipe.parts:
        steps.append(
            (
                f"Parts built for Glaise3D {version}",
                lambda: _parts(recipe, folder, engines, version=version, uv=uv, source=parts),
            )
        )
    steps.append(("Last touches", lambda: _finish(recipe, folder, workers)))
    return steps


def _sync(environment: Environment, folder: Path, engines: Path, workers: Path, uv: str) -> None:
    project = workers / environment.project
    command = [
        uv, "sync", "--project", str(project), "--frozen", "--no-dev", "--no-install-project",
        "--python", environment.python,
    ]  # fmt: skip
    for extra in environment.extras:
        command += ["--extra", extra]
    for package in environment.ours:
        command += ["--no-install-package", package]
    env = {**_uv_env(engines), "UV_PROJECT_ENVIRONMENT": str(folder / environment.folder)}
    _run(command, env)


def _wheel(environment: Environment, wheel: File, folder: Path, engines: Path, uv: str) -> None:
    path = _download(wheel, engines)
    python = folder / environment.folder / "bin" / "python"
    _run([uv, "pip", "install", "--python", str(python), "--no-deps", str(path)], _uv_env(engines))


def _unpack_archive(archive: Archive, folder: Path, engines: Path) -> None:
    path = _download(archive.file, engines)
    target = folder / archive.folder
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    with tarfile.open(path) as tar:
        for member in tar.getmembers():
            parts = PurePosixPath(member.name).parts[archive.strip :]
            if not parts:
                continue
            # A list of names to keep is a list of files at the top of the archive.
            if archive.keep and (len(parts) > 1 or not _kept(parts[0], archive.keep)):
                continue
            member.name = str(PurePosixPath(*parts))
            tar.extract(member, target, filter="data")


def _kept(name: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatch(name, pattern) for pattern in patterns)


def _parts(
    recipe: Recipe, folder: Path, engines: Path, *, version: str, uv: str, source: str | None
) -> None:
    """The parts built for this release: `wheels/<environment>/*.whl`, installed into that
    environment, and folders (`code/`, `cuda/`) put into the engine as they are.

    They come from the release of this version of Glaise3D, as one archive per worker with its
    SHA-256 beside it, or from `source`: another address or a folder that holds the same files
    (a build of one's own, a mirror).
    """
    name = f"glaise3d-engine-{recipe.worker}-{version}.tar.gz"
    base = source or RELEASES.format(version=version)
    if "://" not in base:
        base = Path(base).resolve().as_uri() + "/"
    base = base if base.endswith("/") else base + "/"
    try:
        with urllib.request.urlopen(base + name + ".sha256", timeout=60) as response:
            sha256 = response.read().decode().split()[0]
    except OSError as error:
        raise InstallError(
            f"the parts of the {recipe.worker} engine are not at {base}: {error}. A build of "
            "the sources has no release; give their folder with GLAISE_ENGINE_PARTS"
        ) from error
    path = _download(File(base + name, sha256), engines)
    unpacked = folder / "parts.unpacking"
    shutil.rmtree(unpacked, ignore_errors=True)
    unpacked.mkdir()
    with tarfile.open(path) as tar:
        tar.extractall(unpacked, filter="data")
    for environment in recipe.environments:
        wheels = sorted((unpacked / "wheels" / environment.folder).glob("*.whl"))
        if wheels:
            python = folder / environment.folder / "bin" / "python"
            command = [uv, "pip", "install", "--python", str(python), "--no-deps", "--reinstall"]
            _run([*command, *map(str, wheels)], _uv_env(engines))
    for part in sorted(unpacked.iterdir()):
        if part.name != "wheels":
            shutil.rmtree(folder / part.name, ignore_errors=True)
            part.rename(folder / part.name)
    shutil.rmtree(unpacked)


def _finish(recipe: Recipe, folder: Path, workers: Path) -> None:
    for name, content in recipe.scripts:
        script = folder / name
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(content)
        script.chmod(0o755)
    for name, target in recipe.links:
        link = folder / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.unlink(missing_ok=True)
        link.symlink_to(target)
    (folder / LAUNCH).write_text(json.dumps(launch_file(recipe), indent=2))
    locks = folder / "locks"
    shutil.rmtree(locks, ignore_errors=True)
    for environment in recipe.environments:
        copy = locks / environment.project / "uv.lock"
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_lock(workers, environment), copy)


def launch_file(recipe: Recipe) -> dict:
    """What `launch.json` holds: read by the control plane, which knows nothing of recipes."""
    launch = asdict(recipe.launch)
    launch["program"] = f"{{engine}}/{launch.pop('python')}/bin/python"
    launch["args"] = ["-m", launch.pop("module")]
    return launch


# ─── Helpers ────────────────────────────────────────────────────────────────────────────────────


def _uv_env(engines: Path) -> dict[str, str]:
    return {
        **os.environ,
        "UV_CACHE_DIR": str(engines / ".uv-cache"),
        "UV_PYTHON_INSTALL_DIR": str(engines / ".python"),
        # Never a Python of the system: the engine must not change when the system does.
        "UV_PYTHON_PREFERENCE": "only-managed",
        # Hard links into the cache: a package that several engines use is stored once, on any
        # file system (a copy-on-write clone would be too, but not every file system has them,
        # and what is shared would not show in what the interface counts).
        "UV_LINK_MODE": "hardlink",
        "UV_NO_PROGRESS": "1",
    }


def _run(command: list[str], env: dict[str, str]) -> None:
    """Run a command; its output goes to the standard error, which is the log of the engine."""
    result = subprocess.run(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    output = result.stdout.decode(errors="replace")
    sys.stderr.write(output)
    if result.returncode != 0:
        tail = "\n".join(output.strip().splitlines()[-5:])
        raise InstallError(f"{Path(command[0]).name} {command[1]} failed: {tail}")


def _download(file: File, engines: Path) -> Path:
    """Download a file once, check its SHA-256, and return where it is."""
    # A folder per file: a wheel must keep its own name, which uv reads its version from.
    downloads = engines / ".downloads" / file.sha256[:16]
    downloads.mkdir(parents=True, exist_ok=True)
    path = downloads / _name(file)
    if path.is_file() and _sha256(path) == file.sha256:
        return path
    partial = path.with_suffix(path.suffix + ".part")
    try:
        with urllib.request.urlopen(file.url, timeout=60) as response, open(partial, "wb") as out:
            shutil.copyfileobj(response, out, length=1 << 20)
    except OSError as error:
        partial.unlink(missing_ok=True)
        raise InstallError(f"cannot download {file.url}: {error}") from error
    if _sha256(partial) != file.sha256:
        partial.unlink()
        raise InstallError(f"{file.url} is not the file expected: its SHA-256 differs")
    partial.rename(path)
    return path


def _name(file: File) -> str:
    return urllib.request.url2pathname(file.url.rsplit("/", 1)[-1]).replace("%2B", "+")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _lock(workers: Path, environment: Environment) -> Path:
    return workers / environment.project / "uv.lock"


def _same(one: Path, other: Path) -> bool:
    return one.is_file() and other.is_file() and one.read_bytes() == other.read_bytes()


def _size(folder: Path) -> int:
    """Bytes on disk, each file counted once even when it is linked from several places."""
    seen: set[tuple[int, int]] = set()
    total = 0
    for path in _walk(folder):
        stat = path.lstat()
        if (stat.st_dev, stat.st_ino) not in seen:
            seen.add((stat.st_dev, stat.st_ino))
            total += stat.st_blocks * 512
    return total


def _walk(folder: Path) -> Iterator[Path]:
    for root, _folders, files in os.walk(folder):
        for name in files:
            yield Path(root) / name
