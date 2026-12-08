"""File selection, completeness and the download loop, with a fake Hub and a temporary cache."""

from __future__ import annotations

import dataclasses
import sys
import threading
import types
from pathlib import Path

import pytest
from conftest import make_job

from glaise_worker import Cancelled, Job, ModelMissing, weights
from glaise_worker.protocol import Progress
from glaise_worker.weights import Listing, ModelUnavailable, Repo, RepoFile

# ─── Selection ──────────────────────────────────────────────────────────────────────────────────

REPOSITORY = [
    RepoFile("model_index.json", 10),
    RepoFile("README.md", 5),
    RepoFile("model_index.json.bak", 3),
    RepoFile("vae/config.json", 40),
    RepoFile("vae/diffusion.safetensors", 60),
    RepoFile("vae_extra/config.json", 7),
    RepoFile("assets/teapot.png", 99),
]


def test_a_repository_without_a_filter_wants_everything():
    repo = Repo("o/m")
    assert all(repo.wants(f.name) for f in REPOSITORY)


def test_folders_are_prefixes_and_files_are_exact_paths():
    repo = Repo("o/m", folders=("vae/",), files=("model_index.json",))
    names = [f.name for f in weights.select_files(repo, REPOSITORY)]
    # "vae_extra/" does not start with "vae/", and "model_index.json.bak" is not the file asked for
    assert names == ["model_index.json", "vae/config.json", "vae/diffusion.safetensors"]


def test_a_folder_prefix_may_stop_inside_a_name():
    repo = Repo("o/m", folders=("vae",))
    assert [f.name for f in weights.select_files(repo, REPOSITORY)] == [
        "vae/config.json",
        "vae/diffusion.safetensors",
        "vae_extra/config.json",
    ]


def test_only_files_wanted_by_exact_name():
    repo = Repo("o/m", files=("README.md",))
    assert [f.name for f in weights.select_files(repo, REPOSITORY)] == ["README.md"]


# ─── The download, against a fake Hub ───────────────────────────────────────────────────────────

CONTENT = {
    "o/first": ("rev1", [RepoFile("a.json", 10), RepoFile("b.bin", 30), RepoFile("skip.md", 99)]),
    "o/second": ("rev2", [RepoFile("c.json", 20), RepoFile("d.bin", 40)]),
}
FIRST = Repo("o/first", files=("a.json", "b.bin"), revision="rev1")
SECOND = Repo("o/second", revision="rev2")


class FakeHub:
    """Writes files where the real cache would, one at a time, and can react after each file."""

    def __init__(self, on_file=None) -> None:
        self.listed: list[str] = []
        self.downloaded: list[tuple[str, str]] = []
        self.on_file = on_file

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
        if self.on_file:
            self.on_file(repo.id, name)


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
    monkeypatch.setattr(weights, "POLL_SECONDS", 0.01)
    return tmp_path / "hf"


def test_nothing_is_found_locally_in_an_empty_cache():
    assert weights.find_local(FIRST) is None


def test_a_full_download_is_found_again_without_the_network(tmp_path):
    job, seen = make_job(tmp_path)
    hub = FakeHub()
    [path] = weights.ensure(job, [FIRST], hub)
    assert path == weights.snapshot_dir(FIRST, "rev1")
    assert hub.downloaded == [("o/first", "a.json"), ("o/first", "b.bin")]  # not skip.md
    assert seen[-1].fraction == 1.0 and "Downloading the model" in seen[-1].label

    second = FakeHub()
    second.list_files = lambda repo: pytest.fail("the network was used")
    assert weights.ensure(job, [FIRST], second) == [path]
    assert weights.find_local(FIRST) == path


def test_a_complete_cache_reports_no_progress(tmp_path):
    weights.ensure(make_job(tmp_path)[0], [FIRST], FakeHub())
    job, seen = make_job(tmp_path)
    weights.ensure(job, [FIRST], FakeHub())
    assert seen == []


def test_a_missing_file_is_the_only_one_fetched_again(tmp_path):
    weights.ensure(make_job(tmp_path)[0], [FIRST], FakeHub())
    (weights.snapshot_dir(FIRST, "rev1") / "a.json").unlink()
    assert weights.find_local(FIRST) is None  # the folder exists, the model is not complete

    hub = FakeHub()
    weights.ensure(make_job(tmp_path)[0], [FIRST], hub)
    assert hub.downloaded == [("o/first", "a.json")]
    assert weights.find_local(FIRST) is not None


def test_a_file_with_the_wrong_size_counts_as_missing(tmp_path):
    weights.ensure(make_job(tmp_path)[0], [FIRST], FakeHub())
    (weights.snapshot_dir(FIRST, "rev1") / "b.bin").write_bytes(b"cut")
    assert weights.find_local(FIRST) is None
    hub = FakeHub()
    weights.ensure(make_job(tmp_path)[0], [FIRST], hub)
    assert hub.downloaded == [("o/first", "b.bin")]


def test_a_damaged_record_is_ignored(tmp_path):
    weights.ensure(make_job(tmp_path)[0], [FIRST], FakeHub())
    record = weights._record_path(FIRST)
    record.write_text("{not json", encoding="utf-8")
    assert weights.find_local(FIRST) is None
    record.write_text('{"revision": "rev1"}', encoding="utf-8")  # a key is missing
    assert weights.find_local(FIRST) is None


def test_the_record_is_ignored_when_the_wanted_selection_changed(tmp_path):
    weights.ensure(make_job(tmp_path)[0], [FIRST], FakeHub())
    assert weights.find_local(FIRST) is not None
    assert weights.find_local(dataclasses.replace(FIRST, files=("a.json",))) is None
    assert weights.find_local(dataclasses.replace(FIRST, folders=("sub/",))) is None


def test_the_record_is_ignored_when_the_pinned_revision_changed(tmp_path):
    weights.ensure(make_job(tmp_path)[0], [FIRST], FakeHub())
    assert weights.find_local(dataclasses.replace(FIRST, revision="rev9")) is None
    # Without a pin, whatever revision was downloaded is acceptable.
    assert weights.find_local(dataclasses.replace(FIRST, revision=None)) is not None


def test_the_record_of_a_repository_does_not_serve_another(tmp_path):
    weights.ensure(make_job(tmp_path)[0], [FIRST], FakeHub())
    assert weights.find_local(SECOND) is None


def test_two_repositories_with_one_complete_list_only_the_other(tmp_path):
    weights.ensure(make_job(tmp_path)[0], [FIRST], FakeHub())
    hub = FakeHub()
    folders = weights.ensure(make_job(tmp_path)[0], [FIRST, SECOND], hub)
    assert hub.listed == ["o/second"]
    assert hub.downloaded == [("o/second", "c.json"), ("o/second", "d.bin")]
    assert folders == [weights.snapshot_dir(FIRST, "rev1"), weights.snapshot_dir(SECOND, "rev2")]


def test_the_folders_come_back_in_the_order_of_the_repositories(tmp_path):
    weights.ensure(make_job(tmp_path)[0], [SECOND], FakeHub())  # the second is the complete one
    folders = weights.ensure(make_job(tmp_path)[0], [SECOND, FIRST], FakeHub())
    assert folders == [weights.snapshot_dir(SECOND, "rev2"), weights.snapshot_dir(FIRST, "rev1")]
    again = weights.ensure(make_job(tmp_path)[0], [FIRST, SECOND], FakeHub())
    assert again == [weights.snapshot_dir(FIRST, "rev1"), weights.snapshot_dir(SECOND, "rev2")]


def test_an_exact_file_the_repository_does_not_hold_is_refused(tmp_path):
    repo = Repo("o/first", files=("a.json", "gone.safetensors"), revision="rev1")
    hub = FakeHub()
    with pytest.raises(ModelUnavailable, match="o/first at revision rev1 does not hold gone"):
        weights.ensure(make_job(tmp_path)[0], [repo], hub)
    assert hub.downloaded == []
    assert weights.find_local(repo) is None


def test_a_folder_with_no_file_in_the_repository_is_refused(tmp_path):
    repo = Repo("o/first", folders=("transformer/",), files=("a.json",), revision="rev1")
    with pytest.raises(ModelUnavailable, match=r"transformer/ \(no file\)"):
        weights.ensure(make_job(tmp_path)[0], [repo], FakeHub())
    assert weights.find_local(repo) is None
    assert weights.model_files("m", [repo]).state != "complete"


def test_a_record_saved_without_a_wanted_file_is_not_complete(tmp_path):
    # Written by a version that did not check the selection: it lists `a.json` alone.
    repo = Repo("o/first", files=("a.json", "gone.safetensors"), revision="rev1")
    weights.ensure(make_job(tmp_path)[0], [Repo("o/first", files=("a.json",))], FakeHub())
    weights._write_record(repo, "rev1", [RepoFile("a.json", 10)])
    assert weights.find_local(repo) is None
    folder = Repo("o/first", folders=("transformer/",), files=("a.json",), revision="rev1")
    weights._write_record(folder, "rev1", [RepoFile("a.json", 10)])
    assert weights.find_local(folder) is None


def test_a_cancellation_while_listing_wins_over_an_incomplete_listing(tmp_path):
    cancel = threading.Event()
    repo = Repo("o/first", files=("gone.safetensors",), revision="rev1")

    class CancelledWhileListing(FakeHub):
        def list_files(self, wanted):
            cancel.set()
            return super().list_files(wanted)

    with pytest.raises(Cancelled):
        weights.ensure(make_job(tmp_path, cancel)[0], [repo], CancelledWhileListing())


def test_progress_never_goes_down_and_ends_at_one_over_all_repositories(tmp_path):
    job, seen = make_job(tmp_path)
    weights.ensure(job, [FIRST, SECOND], FakeHub())
    fractions = [p.fraction for p in seen]
    assert fractions == sorted(fractions)
    assert fractions[0] == 0.0 and fractions[-1] == 1.0
    assert {p.stage for p in seen} == {"downloading"}
    # 40 of 100 expected bytes are on disk once the first repository is done.
    assert any(abs(f - 0.4) < 1e-9 for f in fractions)


def test_a_file_done_before_the_first_look_is_still_counted(tmp_path, monkeypatch):
    class AlreadyDone:
        """A download thread that has finished by the time the job thread looks at it."""

        def __init__(self, target, name, daemon):
            self.target = target

        def start(self):
            self.target()

        def join(self, timeout=None):
            pass

        def is_alive(self):
            return False

    monkeypatch.setattr(weights, "threading", types.SimpleNamespace(Thread=AlreadyDone))
    job, seen = make_job(tmp_path)
    weights.ensure(job, [FIRST, SECOND], FakeHub())
    # One report after each file: 10, 40, 60 and 100 of the 100 expected bytes.
    assert [p.fraction for p in seen] == [0.0, 0.1, 0.4, 0.6, 1.0, 1.0]


def test_the_progress_follows_a_file_that_is_being_written(tmp_path):
    reached = threading.Event()
    seen: list[Progress] = []

    def publish(progress: Progress) -> None:
        seen.append(progress)
        if abs(progress.fraction - 0.75) < 1e-9:
            reached.set()

    output = tmp_path / "jobs" / "j"
    output.mkdir(parents=True)
    job = Job("j", tmp_path, output, threading.Event(), publish)

    class Slow(FakeHub):
        def download(self, repo, name, revision):
            # Large files are written in the store shared by every repository.
            partial = weights.hub_cache() / "blobs" / "ab" / "abc.incomplete"
            partial.parent.mkdir(parents=True, exist_ok=True)
            partial.write_bytes(b"x" * 20)  # half of the 30 expected for this file
            assert reached.wait(timeout=10), "the growing file was not reported"
            partial.unlink()
            super().download(repo, name, revision)

    repo = Repo("o/first", files=("a.json", "b.bin"), revision="rev1")
    done = weights.snapshot_dir(repo, "rev1") / "a.json"  # 10 bytes of the 40 are already there
    done.parent.mkdir(parents=True)
    done.write_bytes(b"x" * 10)
    weights.ensure(job, [repo], Slow())
    assert seen[-1].fraction == 1.0


def test_unfinished_bytes_are_counted_in_the_repository_and_in_the_shared_store():
    repo = Repo("o/m")
    assert weights._unfinished_bytes(repo) == 0  # no folder at all
    own = weights.repo_dir(repo) / "blobs"
    own.mkdir(parents=True)
    (own / "one.incomplete").write_bytes(b"x" * 5)
    assert weights._unfinished_bytes(repo) == 5
    shared = weights.hub_cache() / "blobs" / "ab" / "cd"
    shared.mkdir(parents=True)
    (shared / "two.incomplete").write_bytes(b"x" * 7)  # in a sub-folder
    assert weights._unfinished_bytes(repo) == 12


def test_finished_blobs_are_not_unfinished_bytes():
    repo = Repo("o/m")
    own = weights.repo_dir(repo) / "blobs"
    shared = weights.hub_cache() / "blobs" / "ab"
    for folder in (own, shared):
        folder.mkdir(parents=True)
        (folder / "0123abcd").write_bytes(b"x" * 100)  # a finished blob has no suffix
        (folder / "notes.incomplete.txt").write_bytes(b"x" * 100)
    assert weights._unfinished_bytes(repo) == 0


def test_a_file_created_at_full_length_but_not_written_counts_for_nothing():
    repo = Repo("o/m")
    shared = weights.hub_cache() / "blobs" / "ab"
    shared.mkdir(parents=True)
    with (shared / "big.incomplete").open("wb") as file:
        file.truncate(50_000_000)  # sparse: no block is allocated yet
    assert weights._unfinished_bytes(repo) < 1_000_000


def test_cancellation_between_files_keeps_the_finished_files_and_the_next_ensure_resumes(tmp_path):
    cancel = threading.Event()
    job, _ = make_job(tmp_path, cancel)
    hub = FakeHub(on_file=lambda repo, name: cancel.set())  # asked to stop during the first file
    with pytest.raises(Cancelled):
        weights.ensure(job, [FIRST], hub)
    assert hub.downloaded == [("o/first", "a.json")]  # the next file did not start
    assert weights.find_local(FIRST) is None
    assert (weights.snapshot_dir(FIRST, "rev1") / "a.json").is_file()

    resumed = FakeHub()
    [path] = weights.ensure(make_job(tmp_path)[0], [FIRST], resumed)
    assert resumed.downloaded == [("o/first", "b.bin")]
    assert weights.find_local(FIRST) == path


def test_cancellation_during_the_last_file_is_still_raised(tmp_path):
    cancel = threading.Event()
    hub = FakeHub(on_file=lambda repo, name: cancel.set() if name == "b.bin" else None)
    with pytest.raises(Cancelled):
        weights.ensure(make_job(tmp_path, cancel)[0], [FIRST], hub)
    assert len(hub.downloaded) == 2
    # Every file arrived before the cancellation was seen: a retry finds them without the network.
    [path] = weights.ensure(make_job(tmp_path)[0], [FIRST], download=False)
    assert path == weights.snapshot_dir(FIRST, "rev1")


def test_an_error_in_the_download_thread_is_raised_in_the_job_thread(tmp_path):
    class Broken(FakeHub):
        def download(self, repo, name, revision):
            raise ConnectionError("offline")

    with pytest.raises(ConnectionError, match="offline"):
        weights.ensure(make_job(tmp_path)[0], [FIRST], Broken())
    assert weights.find_local(FIRST) is None


# ─── Gated repositories ─────────────────────────────────────────────────────────────────────────


@pytest.fixture
def fake_hub_library(monkeypatch):
    """A `huggingface_hub.errors` with the one class the SDK looks for: the library is not here."""
    library = types.ModuleType("huggingface_hub")
    errors = types.ModuleType("huggingface_hub.errors")

    class GatedRepoError(Exception):
        pass

    errors.GatedRepoError = GatedRepoError
    library.errors = errors
    monkeypatch.setitem(sys.modules, "huggingface_hub", library)
    monkeypatch.setitem(sys.modules, "huggingface_hub.errors", errors)
    return GatedRepoError


def test_a_gated_repository_is_explained_with_its_name_and_where_to_ask(fake_hub_library):
    repo = Repo("meta/dino", access_url="https://example.org/meta/dino")
    refusal = fake_hub_library("403")
    with pytest.raises(ModelUnavailable) as raised, weights._explained(repo):
        raise refusal
    message = str(raised.value)
    assert "meta/dino" in message and "https://example.org/meta/dino" in message
    assert "HF_TOKEN" in message and "Models window" in message
    assert raised.value.__cause__ is refusal


def test_a_gated_repository_without_a_page_points_to_its_hub_page(fake_hub_library):
    with (
        pytest.raises(ModelUnavailable, match=r"https://huggingface\.co/meta/dino"),
        weights._explained(Repo("meta/dino")),
    ):
        raise fake_hub_library("403")


def test_a_gated_repository_is_asked_for_before_the_others(tmp_path):
    gated = Repo("o/second", revision="rev2", access_url="https://example.org/o/second")

    class Refusing(FakeHub):
        def download(self, repo, name, revision):
            if repo.access_url:
                raise ModelUnavailable("ask for access first")
            super().download(repo, name, revision)

    hub = Refusing()
    with pytest.raises(ModelUnavailable, match="ask for access first"):
        weights.ensure(make_job(tmp_path)[0], [FIRST, gated], hub)
    # The refusal came before a single byte of the open repository was fetched.
    assert hub.downloaded == []

    # Once access is given, the folders still come back in the order they were asked for.
    open_hub = FakeHub()
    folders = weights.ensure(make_job(tmp_path)[0], [FIRST, gated], open_hub)
    assert open_hub.downloaded[0][0] == "o/second"
    assert folders == [weights.snapshot_dir(FIRST, "rev1"), weights.snapshot_dir(gated, "rev2")]


def test_other_errors_pass_through_the_explanation(fake_hub_library):
    with pytest.raises(ConnectionError), weights._explained(Repo("meta/dino")):
        raise ConnectionError("offline")


def test_no_error_means_nothing_to_explain():
    with weights._explained(Repo("meta/dino")):
        pass  # the library is not even looked for


def test_hub_cache_follows_hf_home(tmp_path):
    assert weights.hub_cache() == tmp_path / "hf" / "hub"
    assert weights.repo_dir(Repo("o/m")) == Path(tmp_path / "hf" / "hub" / "models--o--m")


def test_status_fetch_and_deletion_work_without_loading(start, monkeypatch):
    from demo_worker import DemoWorker

    class ManagedWorker(DemoWorker):
        models = [
            dataclasses.replace(DemoWorker.models[0], repos=(FIRST, SECOND)),
            *DemoWorker.models[1:],
        ]

    fetching = threading.Event()
    release = threading.Event()

    def pause_after_file(repo, name):
        if (repo, name) == (FIRST.id, "a.json"):
            fetching.set()
            assert release.wait(5)

    hub = FakeHub(on_file=pause_after_file)
    monkeypatch.setattr(weights, "HubClient", lambda: hub)
    client = start(ManagedWorker(speed=0.01))
    model = ManagedWorker.models[0].id

    def files():
        return client.status()["files"][0]

    assert files() == {"model": model, "state": "missing", "disk_mb": 0}
    assert client.status()["files_disk_mb"] == 0
    assert hub.listed == []
    assert client.post("/v1/fetch", {"job_id": "download"}) == (200, {"job_id": "download"})
    try:
        assert fetching.wait(5)
        status = client.status()
        assert status["busy"]
        assert status["job"]["kind"] == "fetch"
        assert files()["state"] == "partial"
        assert client.post("/v1/files/delete")[0] == 409
        assert client.post("/v1/park")[0] == 409
        assert client.run("too-early")[0] == 409
    finally:
        release.set()

    job, seen = client.wait()
    assert job["state"] == "succeeded"
    assert seen[-1][1] == 1
    assert client.status()["model"]["placement"] == "none"
    assert files()["state"] == "complete"
    assert files()["disk_mb"] == 1
    assert client.status()["files_disk_mb"] == 1

    assert client.post("/v1/load", {"job_id": "load"})[0] == 200
    assert client.wait()[0]["state"] == "succeeded"
    assert client.post("/v1/files/delete")[0] == 409
    assert client.post("/v1/unload")[0] == 200
    assert client.post("/v1/files/delete")[0] == 200
    assert client.post("/v1/files/delete")[0] == 200
    assert files()["state"] == "missing"
    assert weights.find_local(FIRST) is None
    assert hub.listed == [FIRST.id, SECOND.id]


def test_cancelled_fetch_can_resume_from_the_files_already_on_disk(tmp_path, monkeypatch):
    from demo_worker import DemoWorker

    from glaise_worker.engine import ApiError, Engine

    class ManagedWorker(DemoWorker):
        models = [dataclasses.replace(DemoWorker.models[0], repos=(FIRST,)), *DemoWorker.models[1:]]

    fetching = threading.Event()
    release = threading.Event()

    def pause_after_file(_repo, name):
        if name == "a.json":
            fetching.set()
            assert release.wait(5)

    hub = FakeHub(on_file=pause_after_file)
    monkeypatch.setattr(weights, "HubClient", lambda: hub)
    engine = Engine(ManagedWorker(), tmp_path)
    engine.fetch({"job_id": "cancelled"})
    try:
        assert fetching.wait(5)
        with pytest.raises(ApiError) as error:
            engine.delete_files({})
        assert error.value.status == 409
        engine.cancel()
    finally:
        release.set()
    engine._thread.join(5)
    status = engine.status()
    assert status.job.state == "cancelled"
    assert status.model.placement == "none"
    assert status.files[0].state == "partial"

    engine.fetch({"job_id": "resume"})
    engine._thread.join(5)
    status = engine.status()
    assert status.job.state == "succeeded"
    assert status.files[0].state == "complete"
    assert hub.downloaded == [(FIRST.id, "a.json"), (FIRST.id, "b.bin")]
    engine.delete_files({})
    assert engine.status().files[0].state == "missing"


# ─── The token entered in the interface ─────────────────────────────────────────────────────────


@pytest.fixture
def recording_hub_library(monkeypatch):
    """A `huggingface_hub` that records the token of each call, and returns one tiny repository."""
    calls: list[tuple[str, str | None]] = []
    library = types.ModuleType("huggingface_hub")

    class HfApi:
        def __init__(self, token=None):
            self.token = token

        def model_info(self, repo_id, revision=None, files_metadata=False):
            calls.append(("list", self.token))
            sibling = types.SimpleNamespace(rfilename="a.json", size=3)
            return types.SimpleNamespace(sha="rev", siblings=[sibling])

    def hf_hub_download(repo_id, name, revision=None, cache_dir=None, token=None):
        calls.append(("download", token))

    library.HfApi = HfApi
    library.hf_hub_download = hf_hub_download
    monkeypatch.setitem(sys.modules, "huggingface_hub", library)
    monkeypatch.setattr(weights, "_token", None)
    return calls


def test_the_token_of_the_interface_is_used_for_every_call_to_the_hub(recording_hub_library):
    hub = weights.HubClient()
    weights.set_token("hf_from_the_interface")
    hub.list_files(Repo("o/m"))
    hub.download(Repo("o/m"), "a.json", "rev")
    assert recording_hub_library == [
        ("list", "hf_from_the_interface"),
        ("download", "hf_from_the_interface"),
    ]


def test_without_a_token_the_hub_library_finds_the_environment_by_itself(recording_hub_library):
    hub = weights.HubClient()
    weights.set_token("hf_x")
    weights.set_token(None)  # what the control plane's `config` without a token amounts to
    hub.list_files(Repo("o/m"))
    hub.download(Repo("o/m"), "a.json", "rev")
    assert recording_hub_library == [("list", None), ("download", None)]


def test_two_selections_of_one_repository_keep_their_own_records(tmp_path):
    whole = weights.Repo("o/first")
    part = weights.Repo("o/first", files=("b.bin",))
    hub = FakeHub()
    weights.ensure(make_job(tmp_path)[0], [whole], hub)
    weights.ensure(make_job(tmp_path)[0], [part], hub)
    assert weights.find_local(whole) is not None
    assert weights.find_local(part) is not None
    weights.delete_repos([part])
    assert weights.find_local(whole) is None


def test_two_selections_of_one_repository_asked_together_are_both_fetched(tmp_path):
    first = Repo("o/first", files=("a.json",), revision="rev1")
    last = Repo("o/first", files=("b.bin",), revision="rev1")
    weights.ensure(make_job(tmp_path)[0], [last], FakeHub())  # the last selection is complete
    assert weights.find_local(first) is None

    with pytest.raises(ModelMissing, match="o/first"):
        weights.ensure(make_job(tmp_path)[0], [first, last], FakeHub(), download=False)

    hub = FakeHub()
    folders = weights.ensure(make_job(tmp_path)[0], [first, last], hub)
    assert hub.downloaded == [("o/first", "a.json")]
    assert folders == [weights.snapshot_dir(first, "rev1"), weights.snapshot_dir(last, "rev1")]
    assert (folders[0] / "a.json").is_file()
    assert weights.find_local(first) is not None

    hub = FakeHub()  # both complete now: nothing is asked, in either order
    assert weights.ensure(make_job(tmp_path)[0], [last, first], hub) == folders
    assert hub.listed == []


def test_two_selections_of_one_repository_both_missing_are_both_fetched(tmp_path):
    first = Repo("o/first", files=("a.json",), revision="rev1")
    last = Repo("o/first", files=("b.bin",), revision="rev1")
    hub = FakeHub()
    folders = weights.ensure(make_job(tmp_path)[0], [first, last], hub)
    assert hub.downloaded == [("o/first", "a.json"), ("o/first", "b.bin")]
    assert folders == [weights.snapshot_dir(first, "rev1")] * 2


def test_deleting_a_model_keeps_the_files_another_model_reads(start, monkeypatch):
    from demo_worker import DemoWorker

    base = dataclasses.replace(DemoWorker.models[0], repos=(FIRST, SECOND))
    lighter = dataclasses.replace(base, id="lighter", title="Lighter", repos=(FIRST,))

    class SharingWorker(DemoWorker):
        models = [base, lighter, *DemoWorker.models[1:]]

    monkeypatch.setattr(weights, "HubClient", FakeHub)
    client = start(SharingWorker(speed=0.01))
    weights.ensure(make_job(client.data_dir)[0], [FIRST, SECOND], FakeHub())

    status, body = client.post("/v1/files/delete", {"model": "lighter"})
    assert status == 409
    assert "has no files of its own" in body["message"]
    assert client.post("/v1/files/delete", {"model": base.id})[0] == 200
    assert weights.find_local(SECOND) is None
    assert weights.find_local(FIRST) is not None  # the lighter version still reads it


def test_deleting_a_model_removes_the_files_it_alone_wants_from_a_shared_repository(tmp_path):
    from demo_worker import DemoWorker

    from glaise_worker.engine import ApiError, Engine

    # Two versions read `a.json` of one repository, each with a file of its own; a third reads
    # `a.json` alone.
    first = Repo("o/first", files=("a.json", "b.bin"), revision="rev1")
    second = Repo("o/first", files=("a.json", "skip.md"), revision="rev1")
    common = Repo("o/first", files=("a.json",), revision="rev1")
    model = DemoWorker.models[0]

    class SharingWorker(DemoWorker):
        models = [
            dataclasses.replace(model, repos=(first,)),
            dataclasses.replace(model, id="second", title="Second", repos=(second,)),
            dataclasses.replace(model, id="common", title="Common", repos=(common,)),
            *DemoWorker.models[1:],
        ]

    engine = Engine(SharingWorker(), tmp_path)
    weights.ensure(make_job(tmp_path)[0], [first, second, common], FakeHub())
    snapshot = weights.snapshot_dir(first, "rev1")

    with pytest.raises(ApiError, match="Common has no files of its own") as error:
        engine.delete_files({"model": "common"})
    assert error.value.status == 409

    engine.delete_files({"model": "second"})  # its own file is `skip.md`
    assert sorted(p.name for p in snapshot.iterdir()) == ["a.json", "b.bin"]
    states = {files.model: files.state for files in engine.status().files}
    assert states == {model.id: "complete", "second": "partial", "common": "complete"}

    engine.delete_files({"model": model.id})
    assert [p.name for p in snapshot.iterdir()] == ["a.json"]
    assert weights.find_local(common) is not None


def _link(repo_id: str, name: str, blob: str, size: int = 1) -> None:
    """Lay a file out as the Hub does: its content in `blobs`, a link to it in the snapshot."""
    folder = weights.repo_dir(Repo(repo_id))
    target = folder / "blobs" / blob
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"x" * size)
    link = folder / "snapshots" / "rev" / name
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target)


def test_a_blob_goes_with_the_last_link_to_it_and_the_folder_with_the_last_file():
    # Two names with the same content share one blob.
    _link("o/m", "encoder/model.bin", "encoder")
    _link("o/m", "variants/small/model.bin", "small")
    _link("o/m", "variants/copy/model.bin", "small")
    full = Repo("o/m", folders=("encoder/", "variants/small/"))
    copy = Repo("o/m", files=("variants/copy/model.bin",))
    blobs = weights.repo_dir(full) / "blobs"

    weights.delete_own_files(full, [copy])
    assert sorted(p.name for p in blobs.iterdir()) == ["small"]  # still read through the copy
    snapshot = weights.repo_dir(full) / "snapshots" / "rev"
    assert [p.relative_to(snapshot).as_posix() for p in snapshot.rglob("*")] == [
        "variants",
        "variants/copy",
        "variants/copy/model.bin",
    ]

    weights.delete_own_files(copy, [full])
    assert not weights.repo_dir(full).exists()


def sharing_engine(tmp_path, *declared):
    """An engine whose models read the given selections, one model per (id, repos) pair."""
    from demo_worker import DemoWorker

    from glaise_worker.engine import Engine

    model = DemoWorker.models[0]

    class SharingWorker(DemoWorker):
        models = [
            dataclasses.replace(model, id=model_id, title=model_id.title(), repos=repos)
            for model_id, repos in declared
        ] + DemoWorker.models  # the demo task needs its own models, which have no files

    return Engine(SharingWorker(), tmp_path)


def test_versions_that_read_the_same_files_lose_them_together(tmp_path):
    # FLUX.2 klein 4B NF4 quantizes the weights of FLUX.2 klein 4B while it loads: one
    # selection, so neither could ever delete its files if each kept them for the other.
    from glaise_worker.engine import ApiError

    full = Repo("o/first", files=("a.json", "b.bin"), revision="rev1")
    other = Repo("o/first", files=("a.json",), revision="rev1")
    engine = sharing_engine(tmp_path, ("full", (full,)), ("nf4", (full,)), ("other", (other,)))
    weights.ensure(make_job(tmp_path)[0], [full, other], FakeHub())

    engine.load({"job_id": "load", "model": "nf4"})
    engine._thread.join(5)
    with pytest.raises(ApiError, match="unload Nf4 first") as error:
        engine.delete_files({"model": "full"})
    assert error.value.status == 409
    engine.unload()

    engine.delete_files({"model": "full"})
    snapshot = weights.snapshot_dir(full, "rev1")
    assert [p.name for p in snapshot.iterdir()] == ["a.json"]  # the other model still reads it
    states = {files.model: files.state for files in engine.status().files}
    assert states == {"full": "partial", "nf4": "partial", "other": "complete"}


def test_a_version_reading_only_shared_files_can_delete_them_once_the_full_model_is_gone(tmp_path):
    from glaise_worker.engine import ApiError

    full = Repo("o/first", files=("a.json", "b.bin"), revision="rev1")
    light = Repo("o/first", files=("a.json",), revision="rev1")
    engine = sharing_engine(tmp_path, ("full", (full,)), ("light", (light,)))
    weights.ensure(make_job(tmp_path)[0], [full, light], FakeHub())

    with pytest.raises(ApiError, match="Light has no files of its own: they are those of Full"):
        engine.delete_files({"model": "light"})
    engine.delete_files({"model": "full"})  # its own file goes, the shared one stays
    assert weights.find_local(light) is not None
    engine.delete_files({"model": "light"})  # the full model is no longer installed
    assert not weights.repo_dir(light).exists()


def test_a_snapshot_folder_that_is_a_link_is_not_entered(tmp_path):
    _link("o/m", "model.bin", "model")
    outside = tmp_path / "outside"
    (outside / "model.bin").parent.mkdir(parents=True)
    (outside / "model.bin").write_bytes(b"keep")
    (weights.repo_dir(Repo("o/m")) / "snapshots" / "elsewhere").symlink_to(outside)

    weights.delete_own_files(Repo("o/m"), [])
    assert (outside / "model.bin").read_bytes() == b"keep"


def test_a_deletion_stopped_between_a_link_and_its_blob_is_finished_by_the_next_one():
    _link("o/m", "own.bin", "own", size=3)
    _link("o/m", "shared.bin", "shared")
    (weights.repo_dir(Repo("o/m")) / "blobs" / "next.incomplete").write_bytes(b"x")
    own = Repo("o/m", files=("own.bin", "shared.bin"))
    keeper = Repo("o/m", files=("shared.bin",))
    # The first deletion removed the link and stopped before the blob.
    (weights.repo_dir(own) / "snapshots" / "rev" / "own.bin").unlink()

    weights.delete_own_files(own, [keeper])
    blobs = weights.repo_dir(own) / "blobs"
    assert sorted(p.name for p in blobs.iterdir()) == ["next.incomplete", "shared"]


def test_a_selection_is_covered_only_by_selections_that_want_all_of_it():
    encoder = Repo("o/m", folders=("encoder/",))
    assert weights.covered(encoder, [Repo("o/m")])
    assert weights.covered(encoder, [Repo("o/m", folders=("enc",))])
    assert not weights.covered(encoder, [Repo("o/m", files=("encoder/model.bin",))])
    assert not weights.covered(encoder, [Repo("o/other")])
    assert not weights.covered(Repo("o/m"), [encoder])
    assert weights.covered(Repo("o/m", files=("encoder/model.bin",)), [encoder])


def _put(repo_id: str, revision: str, name: str, mib: int) -> None:
    path = weights.snapshot_dir(Repo(repo_id), revision) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as file:
        file.truncate(mib * 1024**2)  # sparse: the apparent size is what is counted


def test_a_model_counts_only_the_files_it_wants_from_a_shared_repository():
    # A quantized version reads the encoder of the full model and brings its own transformer.
    _put("o/m", "rev", "encoder/model.bin", 8)
    _put("o/m", "rev", "transformer/model.bin", 10)
    _put("o/m", "rev", "variants/small/model.bin", 5)
    full = Repo("o/m", folders=("encoder/", "transformer/"))
    small = Repo("o/m", folders=("encoder/",), files=("variants/small/model.bin",))

    assert weights.model_files("full", [full]).disk_mb == 18
    assert weights.model_files("small", [small]).disk_mb == 13


def test_a_model_whose_shared_files_alone_are_present_is_partial():
    _put("o/m", "rev", "encoder/model.bin", 8)
    small = Repo("o/m", folders=("encoder/",), files=("variants/small/model.bin",))
    other = Repo("o/m", files=("variants/other/model.bin",))

    assert weights.model_files("small", [small]).state == "partial"
    assert weights.model_files("small", [small]).disk_mb == 8
    assert weights.model_files("other", [other]).state == "missing"
    assert weights.model_files("other", [other]).disk_mb == 0


def test_a_file_kept_in_two_snapshots_is_counted_once():
    _put("o/m", "old", "model.bin", 4)
    _put("o/m", "new", "model.bin", 4)
    assert weights.model_files("m", [Repo("o/m")]).disk_mb == 4


def test_a_pinned_revision_counts_only_its_own_snapshot():
    _put("o/m", "old", "model.bin", 4)
    _put("o/m", "new", "extra.bin", 2)
    assert weights.model_files("m", [Repo("o/m", revision="old")]).disk_mb == 4


def test_repositories_read_by_several_models_are_counted_once_in_the_total():
    _put("o/m", "rev", "encoder/model.bin", 8)
    _put("o/m", "rev", "transformer/model.bin", 10)
    _put("o/m", "rev", "variants/small/model.bin", 5)
    _put("o/other", "rev", "model.bin", 2)
    full = Repo("o/m", folders=("encoder/", "transformer/"))
    small = Repo("o/m", folders=("encoder/",), files=("variants/small/model.bin",))

    assert weights.disk_mb([full, small, Repo("o/other")]) == 25


# The tests above write real files in the snapshots. The Hub writes the content in `blobs` and
# links to it from each snapshot: the size must follow the links, and count a blob once.


def _put_as_the_hub_does(repo_id: str, files: dict[str, int], revision: str = "a" * 40) -> None:
    """Lay files out as the Hub does: content in `blobs`, links to it in a snapshot."""
    folder = weights.hub_cache() / ("models--" + repo_id.replace("/", "--"))
    for index, (name, size) in enumerate(files.items()):
        blob = folder / "blobs" / f"blob{index}"
        blob.parent.mkdir(parents=True, exist_ok=True)
        blob.write_bytes(b"x" * size)
        link = folder / "snapshots" / revision / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(blob)


def test_the_size_follows_the_links_of_the_hub_layout_and_counts_each_blob_once():
    mib = 1024**2
    _put_as_the_hub_does(
        "o/shared",
        {
            "vae/model.safetensors": 1 * mib,
            "variants/small/model.safetensors": 2 * mib,
            "variants/large/model.safetensors": 4 * mib,
            "extra/unused.safetensors": 8 * mib,
        },
    )
    # Two names of one snapshot can link to one blob: the size counts the blob, not the names.
    snapshot = weights.hub_cache() / "models--o--shared" / "snapshots" / ("a" * 40)
    blob = (snapshot / "vae" / "model.safetensors").resolve()
    (snapshot / "vae" / "alias.safetensors").symlink_to(blob)
    small = Repo("o/shared", folders=("vae/",), files=("variants/small/model.safetensors",))
    large = Repo("o/shared", folders=("vae/",), files=("variants/large/model.safetensors",))

    assert weights.model_files("small", [small]).disk_mb == 3
    assert weights.model_files("large", [large]).disk_mb == 5
    assert weights.model_files("all", [Repo("o/shared")]).disk_mb == 15
    # A blob that two selections of one model both want counts once.
    assert weights.model_files("both", [small, large]).disk_mb == 7
    # The total of the worker walks `blobs` and the snapshots: a blob seen in both counts once.
    assert weights.disk_mb([small, large]) == 15


def test_the_size_of_a_model_includes_a_download_still_running():
    _put_as_the_hub_does("o/m", {"a.json": 10})
    blobs = weights.hub_cache() / "models--o--m" / "blobs"
    (blobs / "next.incomplete").write_bytes(b"x" * 1024**2)
    files = weights.model_files("m", [Repo("o/m", files=("a.json", "b.bin"))])
    assert files.state == "partial"
    assert files.disk_mb == 2
