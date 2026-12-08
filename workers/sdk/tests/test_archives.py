"""Archives: download from an address, SHA-256 check, unpacking, resuming, deleting (ADR 0057).

The addresses are local: `file://` and absolute paths, and a small HTTP server on an ephemeral
port that understands ranges, for what only HTTP does (resuming, an error answer).
"""

from __future__ import annotations

import dataclasses
import hashlib
import http.server
import io
import json
import threading
import zipfile
from pathlib import Path

import pytest
from conftest import make_job

from glaise_worker import Cancelled, ModelMissing, archives
from glaise_worker.archives import Archive
from glaise_worker.weights import ModelUnavailable

CONTENT = {
    "package/__init__.py": b"VALUE = 42\n",
    "package-1.0.dist-info/licenses/LICENSE.txt": b"A licence\n",
    "_extension.bin": bytes(range(256)) * 4096,  # 1 MiB, so that a download takes several pieces
}


def zipped(content: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for name, data in content.items():
            archive.writestr(name, data)
    return buffer.getvalue()


WHEEL = zipped(CONTENT)
SHA256 = hashlib.sha256(WHEEL).hexdigest()


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path / "models" / "huggingface"))
    monkeypatch.setattr(archives, "CHUNK", 64 * 1024)


@pytest.fixture
def wheel_file(tmp_path) -> Path:
    path = tmp_path / "served" / "package-1.0-py3-none-any.whl"
    path.parent.mkdir()
    path.write_bytes(WHEEL)
    return path


def archive_at(url: str, **changes) -> Archive:
    return dataclasses.replace(Archive("package", url, SHA256, len(WHEEL)), **changes)


# ─── Downloading, checking, unpacking ───────────────────────────────────────────────────────────


def test_a_missing_archive_is_downloaded_checked_and_unpacked(tmp_path, wheel_file):
    archive = archive_at(wheel_file.as_uri())
    assert archives.find_local(archive) is None
    assert archives.model_files("m", [archive]).state == "missing"

    job, seen = make_job(tmp_path)
    (folder,) = archives.ensure(job, [archive])

    assert folder == archives.find_local(archive)
    assert folder.parent == tmp_path / "models" / "huggingface" / "glaise" / "archives"
    for name, data in CONTENT.items():
        assert (folder / name).read_bytes() == data
    assert sorted(p.name for p in folder.parent.iterdir()) == ["package"]  # nothing left beside
    files = archives.model_files("m", [archive])
    assert (files.state, files.disk_mb) == ("complete", 2)
    fractions = [p.fraction for p in seen]
    assert fractions == sorted(fractions)
    assert fractions[-1] == 1.0
    assert all(p.stage == "downloading" for p in seen)


def test_an_absolute_path_is_read_as_a_local_file(tmp_path, wheel_file):
    job, _ = make_job(tmp_path)
    (folder,) = archives.ensure(job, [archive_at(str(wheel_file))])
    assert (folder / "package" / "__init__.py").is_file()


def test_an_unpacked_archive_is_found_again_without_any_network(tmp_path, wheel_file):
    job, _ = make_job(tmp_path)
    archives.ensure(job, [archive_at(wheel_file.as_uri())])
    wheel_file.unlink()
    job, seen = make_job(tmp_path)
    assert archives.ensure(job, [archive_at(wheel_file.as_uri())])
    assert seen == []


def test_without_the_right_to_download_a_missing_archive_is_refused(tmp_path, wheel_file):
    job, seen = make_job(tmp_path)
    with pytest.raises(ModelMissing, match="Models window"):
        archives.ensure(job, [archive_at(wheel_file.as_uri())], download=False)
    assert seen == []
    assert not archives.archives_root().exists()


def test_a_file_with_another_sha256_is_deleted_and_nothing_is_unpacked(tmp_path, wheel_file):
    job, _ = make_job(tmp_path)
    archive = archive_at(wheel_file.as_uri(), sha256="0" * 64)
    with pytest.raises(ModelUnavailable, match="SHA-256 differs"):
        archives.ensure(job, [archive])
    assert list(archives.archives_root().iterdir()) == []
    assert archives.model_files("m", [archive]).state == "missing"


def test_the_sha256_may_be_written_in_capitals(tmp_path, wheel_file):
    job, _ = make_job(tmp_path)
    archive = archive_at(wheel_file.as_uri(), sha256=SHA256.upper())
    archives.ensure(job, [archive])
    assert archives.find_local(archive) is not None


def test_a_file_larger_than_declared_is_refused(tmp_path, wheel_file):
    job, _ = make_job(tmp_path)
    with pytest.raises(ModelUnavailable, match="more than the"):
        archives.ensure(job, [archive_at(wheel_file.as_uri(), size=1000)])
    assert list(archives.archives_root().iterdir()) == []


def test_without_a_declared_size_the_progress_follows_the_length_the_server_gives(
    tmp_path, wheel_file
):
    job, seen = make_job(tmp_path)
    archives.ensure(job, [archive_at(wheel_file.as_uri(), size=None)])
    assert 0 < seen[2].fraction < 1
    assert f"/ {len(WHEEL) / 1e6:.0f} MB" in seen[2].label


def test_an_entry_outside_the_folder_is_refused(tmp_path):
    escaping = zipped({"../outside.txt": b"no"})
    path = tmp_path / "bad.whl"
    path.write_bytes(escaping)
    archive = Archive("bad", path.as_uri(), hashlib.sha256(escaping).hexdigest())
    job, _ = make_job(tmp_path)
    with pytest.raises(ModelUnavailable, match="outside its folder"):
        archives.ensure(job, [archive])
    assert not (tmp_path / "models" / "huggingface" / "glaise" / "outside.txt").exists()
    assert archives.find_local(archive) is None


def test_a_file_that_is_not_a_zip_is_refused(tmp_path):
    path = tmp_path / "plain.whl"
    path.write_bytes(b"not a zip")
    archive = Archive("plain", path.as_uri(), hashlib.sha256(b"not a zip").hexdigest())
    job, _ = make_job(tmp_path)
    with pytest.raises(ModelUnavailable, match="not a zip"):
        archives.ensure(job, [archive])
    assert archives.find_local(archive) is None


def test_a_folder_unpacked_from_another_file_is_replaced_and_counted_until_then(
    tmp_path, wheel_file
):
    older = zipped({"package/__init__.py": b"VALUE = 1\n", "old-only.txt": b"x" * 3_000_000})
    old_file = tmp_path / "old.whl"
    old_file.write_bytes(older)
    old = Archive("package", old_file.as_uri(), hashlib.sha256(older).hexdigest())
    job, _ = make_job(tmp_path)
    archives.ensure(job, [old])

    new = archive_at(wheel_file.as_uri())
    assert archives.find_local(new) is None
    assert archives.model_files("m", [new]).state == "missing"
    assert archives.disk_mb([new]) == 3  # the older folder still occupies the volume

    archives.ensure(job, [new])
    folder = archives.find_local(new)
    assert folder is not None
    assert (folder / "package" / "__init__.py").read_bytes() == b"VALUE = 42\n"
    assert not (folder / "old-only.txt").exists()
    assert archives.find_local(old) is None


def test_deleting_removes_the_folder_and_what_a_download_left(tmp_path, wheel_file):
    archive = archive_at(wheel_file.as_uri())
    job, _ = make_job(tmp_path)
    archives.ensure(job, [archive])
    (archives.archives_root() / "package.download").write_bytes(b"left over")
    (archives.archives_root() / "package.unpacking").mkdir()
    archives.delete([archive])
    assert list(archives.archives_root().iterdir()) == []
    assert archives.model_files("m", [archive]).state == "missing"
    archives.delete([archive])  # twice is harmless


# ─── Over HTTP: errors and resuming ─────────────────────────────────────────────────────────────


class RangeServer(http.server.ThreadingHTTPServer):
    """Serves `files` (path -> bytes), honours `Range: bytes=N-`, and records the ranges asked.

    With `stop_after` set, an answer announces all its bytes and sends that many only. What comes
    next is `then`: "close" the connection, or "stall", silent until `release` is set. `chunked`
    announces the bytes as one chunk (`Transfer-Encoding`) instead of with a `Content-Length`;
    `framed = False` announces nothing: the answer ends when the connection closes.
    """

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files
        self.ranges: list[str | None] = []
        self.stop_after: int | None = None
        self.then = "close"
        self.chunked = False
        self.framed = True
        self.release = threading.Event()
        super().__init__(("127.0.0.1", 0), RangeHandler)

    def url(self, path: str) -> str:
        host, port = self.server_address[:2]
        return f"http://{host}:{port}{path}"


class RangeHandler(http.server.BaseHTTPRequestHandler):
    server: RangeServer

    def do_GET(self) -> None:  # the name http.server calls
        data = self.server.files.get(self.path)
        asked = self.headers.get("Range")
        self.server.ranges.append(asked)
        if data is None:
            self.send_error(404, "Not Found")
            return
        start = int(asked.removeprefix("bytes=").rstrip("-")) if asked else 0
        if start >= len(data):
            self.send_error(416, "Range Not Satisfiable")
            return
        body = data[start:]
        self.send_response(206 if asked else 200)
        if asked:
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        if self.server.chunked:
            self.send_header("Transfer-Encoding", "chunked")
        elif self.server.framed:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.server.chunked:
            self.wfile.write(f"{len(body):x}\r\n".encode())
        self.wfile.write(body[: self.server.stop_after])
        if self.server.stop_after is not None and self.server.then == "stall":
            self.wfile.flush()
            self.server.release.wait(10)

    def log_message(self, *_args) -> None:
        return None


@pytest.fixture
def server():
    server = RangeServer({"/package.whl": WHEEL})
    serve = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    serve.daemon = True
    serve.start()
    yield server
    server.release.set()
    server.shutdown()
    server.server_close()


def test_an_address_that_answers_an_error_says_so(tmp_path, server):
    job, _ = make_job(tmp_path)
    with pytest.raises(ModelUnavailable, match="answered 404"):
        archives.ensure(job, [archive_at(server.url("/elsewhere.whl"))])


def test_an_address_that_cannot_be_reached_says_so(tmp_path):
    job, _ = make_job(tmp_path)
    with pytest.raises(ModelUnavailable, match="cannot be read"):
        archives.ensure(job, [archive_at((tmp_path / "nothing.whl").as_uri())])


def test_a_cancelled_download_keeps_what_arrived_and_the_next_one_resumes(tmp_path, server):
    archive = archive_at(server.url("/package.whl"))
    cancel = threading.Event()
    job, seen = make_job(tmp_path, cancel)

    def cancel_after_two_pieces(progress) -> None:
        seen.append(progress)
        if len(seen) == 3:
            cancel.set()

    job._publish = cancel_after_two_pieces
    with pytest.raises(Cancelled):
        archives.ensure(job, [archive])
    kept = (archives.archives_root() / "package.download").stat().st_size
    assert 0 < kept < len(WHEEL)
    assert archives.model_files("m", [archive]).state == "partial"

    job, _ = make_job(tmp_path)
    (folder,) = archives.ensure(job, [archive])
    assert server.ranges == [None, f"bytes={kept}-"]
    assert (folder / "_extension.bin").read_bytes() == CONTENT["_extension.bin"]


@pytest.mark.parametrize("declared", [len(WHEEL), None], ids=["declared size", "Content-Length"])
def test_a_download_the_server_cuts_short_is_kept_and_the_next_one_resumes(
    tmp_path, server, declared
):
    archive = archive_at(server.url("/package.whl"), size=declared)
    server.stop_after = 300_000
    job, _ = make_job(tmp_path)
    with pytest.raises(ModelUnavailable) as raised:
        archives.ensure(job, [archive])
    message = str(raised.value)
    assert f"stopped after 300000 of {len(WHEEL)} bytes (the connection closed)" in message
    assert "Try again" in message
    assert "SHA-256" not in message  # an incomplete file is not checked, let alone blamed
    assert (archives.archives_root() / "package.download").stat().st_size == 300_000
    assert archives.model_files("m", [archive]).state == "partial"

    server.stop_after = None
    job, _ = make_job(tmp_path)
    (folder,) = archives.ensure(job, [archive])
    assert server.ranges == [None, "bytes=300000-"]
    assert (folder / "_extension.bin").read_bytes() == CONTENT["_extension.bin"]


def test_a_resumed_download_cut_short_again_keeps_both_parts(tmp_path, server):
    archive = archive_at(server.url("/package.whl"), size=None)
    server.stop_after = 300_000
    for received in (300_000, 600_000):
        job, _ = make_job(tmp_path)
        with pytest.raises(ModelUnavailable, match=f"after {received} of {len(WHEEL)} bytes"):
            archives.ensure(job, [archive])
        assert (archives.archives_root() / "package.download").stat().st_size == received
    assert server.ranges == [None, "bytes=300000-"]


def test_a_resumed_answer_without_a_length_is_measured_by_its_content_range(tmp_path, server):
    archive = archive_at(server.url("/package.whl"), size=None)
    server.stop_after = 300_000
    job, _ = make_job(tmp_path)
    with pytest.raises(ModelUnavailable, match="after 300000 of"):
        archives.ensure(job, [archive])

    server.framed = False  # no Content-Length: only the Content-Range says where the file ends
    job, _ = make_job(tmp_path)
    with pytest.raises(ModelUnavailable, match=f"after 600000 of {len(WHEEL)} bytes"):
        archives.ensure(job, [archive])
    assert (archives.archives_root() / "package.download").stat().st_size == 600_000


def test_a_whole_file_smaller_than_the_declared_size_is_left_to_the_checksum(tmp_path, server):
    # The declared size feeds the progress bar; what the server announces and sends in full is a
    # whole transfer, and the SHA-256 says whether it is the right file.
    archive = archive_at(server.url("/package.whl"), size=len(WHEEL) + 1)
    job, _ = make_job(tmp_path)
    (folder,) = archives.ensure(job, [archive])
    assert server.ranges == [None]
    assert (folder / "_extension.bin").read_bytes() == CONTENT["_extension.bin"]


def test_a_server_that_goes_silent_half_way_says_so_and_what_arrived_is_kept(
    tmp_path, server, monkeypatch
):
    monkeypatch.setattr(archives, "TIMEOUT", 0.2)
    archive = archive_at(server.url("/package.whl"))
    server.stop_after, server.then = 300_000, "stall"
    job, _ = make_job(tmp_path)
    with pytest.raises(ModelUnavailable, match="timed out") as raised:
        archives.ensure(job, [archive])
    assert f"of {len(WHEEL)} bytes" in str(raised.value)
    assert "Try again" in str(raised.value)
    kept = (archives.archives_root() / "package.download").stat().st_size
    assert 0 < kept <= 300_000  # whole pieces only: the one that was arriving is lost

    server.stop_after = None
    job, _ = make_job(tmp_path)
    archives.ensure(job, [archive])
    assert server.ranges == [None, f"bytes={kept}-"]
    assert archives.find_local(archive) is not None


def test_a_broken_transfer_of_unknown_length_says_so_and_what_arrived_is_kept(tmp_path, server):
    archive = archive_at(server.url("/package.whl"), size=None)
    server.stop_after, server.chunked = 300_000, True
    job, _ = make_job(tmp_path)
    with pytest.raises(ModelUnavailable, match=r"stopped after \d+ bytes \(IncompleteRead"):
        archives.ensure(job, [archive])
    assert (archives.archives_root() / "package.download").is_file()
    assert archives.model_files("m", [archive]).state == "partial"


def test_a_whole_file_left_by_an_earlier_attempt_is_checked_without_asking_again(tmp_path, server):
    root = archives.archives_root()
    root.mkdir(parents=True)
    (root / "package.download").write_bytes(WHEEL)
    job, _ = make_job(tmp_path)
    archives.ensure(job, [archive_at(server.url("/package.whl"))])
    assert server.ranges == []


def test_a_server_that_has_nothing_after_what_is_here_leaves_the_decision_to_the_check(
    tmp_path, server
):
    root = archives.archives_root()
    root.mkdir(parents=True)
    (root / "package.download").write_bytes(WHEEL)
    job, _ = make_job(tmp_path)
    archives.ensure(job, [archive_at(server.url("/package.whl"), size=None)])
    assert server.ranges == [f"bytes={len(WHEEL)}-"]


# ─── Through the protocol ───────────────────────────────────────────────────────────────────────


def test_status_fetch_and_deletion_of_a_model_made_of_an_archive(start, wheel_file):
    from demo_worker import DemoWorker

    archive = archive_at(wheel_file.as_uri())

    class ArchiveWorker(DemoWorker):
        models = [
            *DemoWorker.models,
            dataclasses.replace(DemoWorker.models[0], id="extension", archives=(archive,)),
        ]

    client = start(ArchiveWorker(speed=0.01))

    def files():
        return {f["model"]: f for f in client.status()["files"]}["extension"]

    assert files() == {"model": "extension", "state": "missing", "disk_mb": 0}
    assert client.status()["files_disk_mb"] == 0
    assert client.post("/v1/fetch", {"job_id": "f", "model": "extension"})[0] == 200
    job, _ = client.wait()
    assert job["state"] == "succeeded"
    assert job["kind"] == "fetch"
    assert files() == {"model": "extension", "state": "complete", "disk_mb": 2}
    assert client.status()["files_disk_mb"] == 2

    assert client.post("/v1/files/delete", {"model": "extension"})[0] == 200
    assert files()["state"] == "missing"
    assert archives.find_local(archive) is None


def test_a_failed_download_is_reported_on_the_fetch_job(start, tmp_path):
    from demo_worker import DemoWorker

    archive = archive_at((tmp_path / "absent.whl").as_uri())

    class ArchiveWorker(DemoWorker):
        models = [
            *DemoWorker.models,
            dataclasses.replace(DemoWorker.models[0], id="extension", archives=(archive,)),
        ]

    client = start(ArchiveWorker(speed=0.01))
    assert client.post("/v1/fetch", {"job_id": "f", "model": "extension"})[0] == 200
    job, _ = client.wait()
    assert job["state"] == "failed"
    assert "cannot be read" in job["error"]["message"]


def test_a_model_with_repositories_and_archives_is_refused_at_start(tmp_path, wheel_file):
    from demo_worker import DemoWorker

    from glaise_worker.engine import Engine
    from glaise_worker.weights import Repo

    class Mixed(DemoWorker):
        models = [
            dataclasses.replace(
                DemoWorker.models[0], repos=(Repo("o/r"),), archives=(archive_at("/x.whl"),)
            ),
            *DemoWorker.models[1:],
        ]

    with pytest.raises(ValueError, match="one or other"):
        Engine(Mixed(), tmp_path)


def test_the_mark_of_completeness_names_the_sha256_and_the_address(tmp_path, wheel_file):
    archive = archive_at(wheel_file.as_uri())
    job, _ = make_job(tmp_path)
    (folder,) = archives.ensure(job, [archive])
    mark = json.loads((folder / archives.MARK).read_text())
    assert mark == {"sha256": SHA256, "url": wheel_file.as_uri()}
