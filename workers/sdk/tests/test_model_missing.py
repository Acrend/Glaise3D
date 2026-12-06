"""The `download` option of `ensure`, and the error it raises when a model may not be fetched."""

from __future__ import annotations

import pytest
from conftest import make_job

from glaise_worker import ModelMissing, errors, weights
from glaise_worker.errors import InvalidParams
from glaise_worker.weights import Listing, Repo, RepoFile

CONTENT = {
    "o/first": ("rev1", [RepoFile("a.json", 10), RepoFile("b.bin", 30)]),
    "o/second": ("rev2", [RepoFile("c.json", 20), RepoFile("d.bin", 40)]),
}
FIRST = Repo("o/first", files=("a.json", "b.bin"), revision="rev1")
SECOND = Repo("o/second", revision="rev2")


class FakeHub:
    """Writes files where the real cache would.

    Every call is recorded so that a test can assert the network was never touched.
    """

    def __init__(self) -> None:
        self.listed: list[str] = []
        self.downloaded: list[tuple[str, str]] = []

    def list_files(self, repo: Repo) -> Listing:
        self.listed.append(repo.id)
        revision, files = CONTENT[repo.id]
        return Listing(revision, files)

    def download(self, repo: Repo, name: str, revision: str) -> None:
        size = {f.name: f.size for f in CONTENT[repo.id][1]}[name]
        target = weights.snapshot_dir(repo, revision) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x" * size)
        self.downloaded.append((repo.id, name))


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
    monkeypatch.setattr(weights, "POLL_SECONDS", 0.01)
    return tmp_path / "hf"


# ─── The exception and its protocol mapping ──────────────────────────────────────────────────────


def test_error_info_maps_model_missing_to_its_code():
    info = errors.error_info(ModelMissing("the model is not here"))
    assert info.code == "model_missing"
    assert info.message == "the model is not here"


def test_the_other_exceptions_keep_their_codes():
    assert errors.error_info(InvalidParams("no")).code == "invalid_params"
    assert errors.error_info(RuntimeError("boom")).code == "internal"


def test_model_missing_is_exported_by_the_package():
    assert ModelMissing is errors.ModelMissing


# ─── ensure with download=False ──────────────────────────────────────────────────────────────────


def test_download_false_on_an_empty_cache_raises_before_touching_the_network(tmp_path):
    job, seen = make_job(tmp_path)
    hub = FakeHub()
    with pytest.raises(ModelMissing):
        weights.ensure(job, [FIRST], hub, download=False)
    assert hub.listed == [] and hub.downloaded == []
    assert seen == []  # no progress at all


def test_the_message_names_only_the_incomplete_repositories(tmp_path):
    weights.ensure(make_job(tmp_path)[0], [FIRST], FakeHub())  # the first is now complete
    with pytest.raises(ModelMissing) as raised:
        weights.ensure(make_job(tmp_path)[0], [FIRST, SECOND], FakeHub(), download=False)
    message = str(raised.value)
    assert "o/second" in message
    assert "o/first" not in message
    assert "download" in message


def test_download_false_after_a_full_download_returns_the_same_folders(tmp_path):
    hub = FakeHub()
    downloaded = weights.ensure(make_job(tmp_path)[0], [FIRST, SECOND], hub)
    again = FakeHub()
    again.list_files = lambda repo: pytest.fail("the network was used")
    folders = weights.ensure(make_job(tmp_path)[0], [FIRST, SECOND], again, download=False)
    assert folders == downloaded
    assert again.listed == [] and again.downloaded == []


def test_the_default_still_downloads(tmp_path):
    job, _ = make_job(tmp_path)
    hub = FakeHub()
    folders = weights.ensure(job, [FIRST], hub)  # no `download` argument: the default fetches
    assert hub.downloaded == [("o/first", "a.json"), ("o/first", "b.bin")]
    assert folders == [weights.snapshot_dir(FIRST, "rev1")]
