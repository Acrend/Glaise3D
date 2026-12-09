"""Error mapping, `Job`, and the failure paths of a worker, driven over HTTP."""

from __future__ import annotations

import threading
import weakref
from dataclasses import dataclass
from pathlib import Path

import pytest

from glaise_worker import (
    Cancelled,
    InvalidParams,
    Job,
    Licence,
    Model,
    Result,
    Worker,
    task,
)
from glaise_worker.errors import error_info
from glaise_worker.protocol import Progress


class OutOfMemoryError(RuntimeError):
    """Stands for `torch.cuda.OutOfMemoryError`: the SDK recognises it by its name."""


class CudaOutOfMemory(OutOfMemoryError):
    """A subclass is recognised too."""


def test_error_mapping():
    assert error_info(MemoryError("no")).code == "out_of_memory"
    assert error_info(OutOfMemoryError("CUDA out of memory")).code == "out_of_memory"
    assert error_info(CudaOutOfMemory("x")).code == "out_of_memory"
    assert error_info(InvalidParams("bad `x`")) == error_info(InvalidParams("bad `x`"))
    assert error_info(InvalidParams("bad `x`")).code == "invalid_params"
    info = error_info(ValueError("boom"))
    assert (info.code, info.message) == ("internal", "boom")
    assert error_info(KeyError()).message  # never empty


def make_job(tmp_path: Path, cancel: threading.Event | None = None) -> tuple[Job, list[Progress]]:
    seen: list[Progress] = []
    job = Job("j", tmp_path, tmp_path / "jobs/j", cancel or threading.Event(), seen.append)
    return job, seen


def test_artefact_describes_a_file_inside_the_data_dir(tmp_path):
    job, _ = make_job(tmp_path)
    (tmp_path / "jobs/j").mkdir(parents=True)
    file = tmp_path / "jobs/j/a.png"
    file.write_bytes(b"12345")
    artefact = job.artefact("image", file, "image/png")
    assert (artefact.role, artefact.path, artefact.bytes) == ("image", "jobs/j/a.png", 5)
    assert artefact.media_type == "image/png"
    assert job.artefact("image", file).media_type == "image/png"  # guessed from the name


def test_artefact_refuses_files_outside_the_data_dir(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    job, _ = make_job(data)
    with pytest.raises(ValueError, match="outside the data directory"):
        job.artefact("x", outside, "text/plain")
    with pytest.raises(ValueError, match="outside"):
        job.artefact("x", data / ".." / "outside.txt", "text/plain")
    (data / "link.txt").symlink_to(outside)  # a link inside that leads out
    with pytest.raises(ValueError, match="outside"):
        job.artefact("x", data / "link.txt", "text/plain")


def test_input_file_accepts_a_file_inside_the_data_dir(tmp_path):
    job, _ = make_job(tmp_path)
    (tmp_path / "jobs/a").mkdir(parents=True)
    (tmp_path / "jobs/a/in.png").write_bytes(b"png")
    assert job.input_file("jobs/a/in.png", "image") == (tmp_path / "jobs/a/in.png").resolve()


def test_input_file_refuses_what_leaves_the_data_dir(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    (data / "link.txt").symlink_to(outside)  # a link inside that leads out
    job, _ = make_job(data)
    for bad in ["../outside.txt", "jobs/../../outside.txt", str(outside), "link.txt"]:
        with pytest.raises(InvalidParams, match="`image`"):
            job.input_file(bad, "image")


def test_input_file_refuses_a_directory_and_a_missing_file(tmp_path):
    job, _ = make_job(tmp_path)
    (tmp_path / "jobs/a").mkdir(parents=True)
    with pytest.raises(InvalidParams, match="`latent`"):
        job.input_file("jobs/a", "latent")
    with pytest.raises(InvalidParams, match=r"`latent`.*nothing\.npz"):
        job.input_file("jobs/a/nothing.npz", "latent")
    with pytest.raises(InvalidParams, match="`latent`"):
        job.input_file(".", "latent")  # the data directory itself


def test_input_file_follows_a_link_that_stays_inside(tmp_path):
    job, _ = make_job(tmp_path)
    (tmp_path / "real.bin").write_bytes(b"1")
    (tmp_path / "alias.bin").symlink_to(tmp_path / "real.bin")
    assert job.input_file("alias.bin", "x") == (tmp_path / "real.bin").resolve()


def test_progress_never_goes_down_and_check_raises_once_cancelled(tmp_path):
    cancel = threading.Event()
    job, seen = make_job(tmp_path, cancel)
    job.progress("a", "A", fraction=0.5)
    job.progress("b", "B", step=1, total=4)  # fraction 0.25 would go down: it stays
    assert [p.fraction for p in seen] == [0.5, 0.5]
    job.progress("c", "C", fraction=7)  # clamped
    assert seen[-1].fraction == 1.0
    cancel.set()
    with pytest.raises(Cancelled):
        job.check()
    with pytest.raises(Cancelled):
        job.progress("d", "D")
    assert seen[-1].stage == "d"  # the report was made before the check


def test_job_result_copies_what_it_is_given(tmp_path):
    job, _ = make_job(tmp_path)
    assert job.result() == Result()
    assert job.result(metadata={"a": 1}).metadata == {"a": 1}


# ─── Failure paths, end to end ──────────────────────────────────────────────────────────────────


@dataclass
class Nothing:
    pass


class Broken(Worker):
    """One task per way of failing, and a `load` that can be made to fail."""

    name = "broken"
    models = [Model("m", "M", Licence("MIT", "allowed"), 1, 2, 1)]
    fail_load: BaseException | None = None
    unloads = 0

    def load(self, model: Model, job: Job) -> None:
        if self.fail_load:
            raise self.fail_load

    def unload(self) -> None:
        self.unloads += 1

    @task("broken.cuda", title="Out of memory like PyTorch", model="m")
    def cuda(self, params: Nothing, job: Job) -> Result:
        raise OutOfMemoryError("CUDA out of memory. Tried to allocate 2 GiB")

    @task("broken.invalid", title="Invalid by the handler", model="m")
    def invalid(self, params: Nothing, job: Job) -> Result:
        raise InvalidParams("`image` is not a picture")

    @task("broken.crash", title="Crash", model="m")
    def crash(self, params: Nothing, job: Job) -> Result:
        raise RuntimeError("secret internals")

    @task("broken.nothing", title="Forgets to return a result", model="m")
    def nothing(self, params: Nothing, job: Job) -> Result:
        return None  # type: ignore[return-value]

    @task("broken.nan", title="Measures something of zero length", lane="cpu")
    def nan(self, params: Nothing, job: Job) -> Result:
        measures = {"amplitude": float("nan"), "ratios": [1.5, float("inf"), -float("inf")]}
        measures["by_scale"] = {float("nan"): 1, float("inf"): 2, -float("inf"): 3, 0.5: 4}
        return job.result(metadata={"measures": measures})

    @task("broken.cpu", title="No model", lane="cpu")
    def cpu(self, params: Nothing, job: Job) -> Result:
        job.progress("x", "X", fraction=0.5)
        return job.result()


def test_a_number_that_is_not_finite_is_written_as_null(start):
    client = start(Broken())
    assert client.run("j", task="broken.nan", params={})[0] == 200
    job, _ = client.wait()  # the client refuses an answer that is not JSON
    assert job["state"] == "succeeded"
    assert job["result"]["metadata"]["measures"] == {
        "amplitude": None,
        "ratios": [1.5, None, None],
        # As keys they stay the text Python wrote before, so a status never fails on them.
        "by_scale": {"NaN": 1, "Infinity": 2, "-Infinity": 3, "0.5": 4},
    }


@dataclass
class Strength:
    strength: float = 1.0


class Scaled(Worker):
    """One task with a number that has no bound."""

    name = "scaled"

    @task("scaled.scale", title="Takes a number", lane="cpu")
    def scale(self, params: Strength, job: Job) -> Result:
        return job.result(metadata={"strength": params.strength})


def test_a_whole_number_too_large_for_a_float_is_answered_invalid_params(start):
    client = start(Scaled())
    status, error = client.run("j", task="scaled.scale", params={"strength": 10**400})
    assert (status, error["code"]) == (400, "invalid_params")
    assert "`strength`" in error["message"]
    assert client.status()["busy"] is False and client.status()["job"] is None

    assert client.run("k", task="scaled.scale", params={"strength": 10**300})[0] == 200
    job, _ = client.wait()
    assert job["result"]["metadata"] == {"strength": 1e300}


@pytest.mark.parametrize(
    ("task_name", "code", "text"),
    [
        ("broken.cuda", "out_of_memory", "CUDA out of memory"),
        ("broken.invalid", "invalid_params", "not a picture"),
        ("broken.crash", "internal", "secret internals"),
        ("broken.nothing", "internal", "must return"),
    ],
)
def test_handler_exceptions_become_failed_jobs_without_a_traceback(start, task_name, code, text):
    worker = Broken()
    client = start(worker)
    assert client.run("j", task=task_name, params={})[0] == 200
    job, _ = client.wait()
    assert job["state"] == "failed"
    assert job["error"]["code"] == code and text in job["error"]["message"]
    assert "Traceback" not in job["error"]["message"]
    expected = "none" if code == "out_of_memory" else "gpu"
    assert client.status()["model"]["placement"] == expected
    assert client.status()["busy"] is False


def test_out_of_memory_calls_unload_defensively(start):
    worker = Broken()
    client = start(worker)
    client.run("j", task="broken.cuda", params={})
    client.wait()
    assert worker.unloads == 1


class Tensor:
    """Stands for what a job holds on the GPU while it works."""


class Hoarder(Worker):
    """Runs out of memory while a step holds a tensor, and looks at that tensor when unloaded."""

    name = "hoarder"
    models = [Model("m", "M", Licence("MIT", "allowed"), 1, 2, 1)]
    held: weakref.ref[Tensor] | None = None
    alive_at_unload: bool | None = None

    def load(self, model: Model, job: Job) -> None:
        pass

    def unload(self) -> None:
        self.alive_at_unload = self.held is not None and self.held() is not None

    def _step(self) -> None:
        tensor = Tensor()
        self.held = weakref.ref(tensor)
        raise OutOfMemoryError("CUDA out of memory. Tried to allocate 4 GiB")

    @task("hoarder.direct", title="Fails in the step that holds the tensor", model="m")
    def direct(self, params: Nothing, job: Job) -> Result:
        self._step()
        return job.result()

    @task("hoarder.wrapped", title="Fails with an error raised from the first one", model="m")
    def wrapped(self, params: Nothing, job: Job) -> Result:
        try:
            self._step()
        except OutOfMemoryError as error:
            raise MemoryError("the step ran out of memory") from error
        return job.result()


@pytest.mark.parametrize("task_name", ["hoarder.direct", "hoarder.wrapped"])
def test_what_a_failed_job_held_is_freed_before_its_model_is_unloaded(start, task_name):
    worker = Hoarder()
    client = start(worker)
    client.run("j", task=task_name, params={})
    job, _ = client.wait()
    assert job["error"]["code"] == "out_of_memory"
    # The error keeps the frames of the step, and they keep the tensor: unloading the model while
    # it lives gives nothing back to the card.
    assert worker.alive_at_unload is False


@pytest.mark.parametrize(
    ("error", "state", "code"),
    [(RuntimeError("disk gone"), "failed", "internal"), (MemoryError(), "failed", "out_of_memory")],
)
def test_a_failed_load_leaves_the_placement_none_after_unloading(start, error, state, code):
    worker = Broken()
    worker.fail_load = error
    client = start(worker)
    client.run("j", task="broken.crash", params={})
    job, seen = client.wait()
    assert (job["state"], job["error"]["code"]) == (state, code)
    assert seen[0][0] == "loading"
    assert client.status()["model"] == {"id": None, "placement": "none"}
    assert worker.unloads >= 1


def test_a_task_without_a_model_does_not_load(start):
    client = start(Broken())
    client.run("j", task="broken.cpu", params={})
    job, seen = client.wait()
    assert job["state"] == "succeeded"
    assert all(stage != "loading" for stage, _ in seen)
    assert client.status()["model"]["placement"] == "none"


def test_cancel_during_loading_leaves_the_placement_none(start):
    class SlowLoad(Broken):
        def load(self, model, job):
            while True:  # a long load that honours cancellation
                job.progress("weights", "Reading weights")

    worker = SlowLoad()
    client = start(worker)
    client.run("k", task="broken.crash", params={})
    client.post("/v1/cancel")
    job, _ = client.wait()
    assert job["state"] == "cancelled"
    assert client.status()["model"]["placement"] == "none"


def test_declarations_are_checked_at_start_up():
    from glaise_worker import create_server

    class NoName(Worker):
        @task("x.y", title="X")
        def y(self, params: Nothing, job: Job) -> Result:
            return job.result()

    class UnknownModel(Worker):
        name = "w"

        @task("x.y", title="X", model="ghost")
        def y(self, params: Nothing, job: Job) -> Result:
            return job.result()

    class NoTask(Worker):
        name = "w"

    for worker, message in [(NoName, "name"), (UnknownModel, "ghost"), (NoTask, "at least one")]:
        with pytest.raises(ValueError, match=message):
            create_server(worker())


def test_two_tasks_of_the_same_name_are_refused_at_start_up(tmp_path):
    from glaise_worker.engine import Engine

    class Twice(Worker):
        name = "twice"

        @task("demo.run", title="First", lane="cpu")
        def first(self, params: Nothing, job: Job) -> Result:
            return job.result()

        @task("demo.run", title="Second", lane="cpu")
        def second(self, params: Nothing, job: Job) -> Result:
            return job.result()

    with pytest.raises(ValueError, match=r"two tasks are named 'demo\.run'.*`first` and `second`"):
        Engine(Twice(), tmp_path)


def test_a_task_redefined_by_a_subclass_under_the_same_method_name_is_one_task(tmp_path):
    from glaise_worker.engine import Engine

    class Base(Worker):
        name = "base"

        @task("demo.run", title="First", lane="cpu")
        def run(self, params: Nothing, job: Job) -> Result:
            return job.result()

    class Derived(Base):
        @task("demo.run", title="Second", lane="cpu")
        def run(self, params: Nothing, job: Job) -> Result:
            return job.result()

    assert [t.title for t in Engine(Derived(), tmp_path).manifest().tasks] == ["Second"]


def test_loading_takes_the_first_part_of_the_progress_bar(start):
    class Reading(Broken):
        def load(self, model, job):
            job.progress("weights", "Reading", fraction=1.0)  # the author's own 0..1

        @task("broken.ok", title="Works", model="m")
        def ok(self, params: Nothing, job: Job) -> Result:
            job.progress("work", "Working", fraction=0.0)
            return job.result()

    client = start(Reading())
    client.run("j", task="broken.ok", params={})
    job, seen = client.wait()
    assert job["state"] == "succeeded"
    # While loading the bar stays within the first fifth; the task then starts from there.
    assert all(f <= 0.2 for stage, f in seen if stage == "loading")
    assert [f for _, f in seen] == sorted(f for _, f in seen)


class PeakWorker(Worker):
    """Reports a peak that differs from the value at the end, and counts the resets."""

    name = "peak"
    models = [Model("m", "M", Licence("MIT", "allowed"), vram_mb=1, ram_mb=1, parked_ram_mb=1)]

    def __init__(self) -> None:
        self.resets = 0

    def reset_vram_peak(self) -> None:
        self.resets += 1

    def vram_used_mb(self) -> int:
        return 100

    def vram_peak_mb(self) -> int:
        return 900

    @task("peak.run", title="Peak", model="m")
    def run(self, params: EmptyParams, job: Job) -> Result:
        return job.result()


@dataclass
class EmptyParams:
    pass


def test_the_vram_peak_hooks_are_called_and_reported(start):
    worker = PeakWorker()
    client = start(worker)
    client.run("j1", task="peak.run", params={})
    job, _ = client.wait()
    assert worker.resets == 1
    assert job["result"]["measure"]["vram_peak_mb"] == 900
    assert client.status()["memory"]["vram_used_mb"] == 100


def test_the_peak_defaults_to_the_vram_used_at_the_end(start):
    class Plain(PeakWorker):
        vram_peak_mb = Worker.vram_peak_mb  # the base class default

    client = start(Plain())
    client.run("j1", task="peak.run", params={})
    job, _ = client.wait()
    assert job["result"]["measure"]["vram_peak_mb"] == 100
