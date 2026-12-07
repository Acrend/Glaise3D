"""Model choice from a task declaration through the engine and handler."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

import pytest
from demo_worker import DemoWorker, GenerateParams
from jsonschema import Draft202012Validator

from glaise_worker import Job, Model, Need, Result, task
from glaise_worker.engine import ApiError, Engine


def run_request(job_id="job", **fields):
    return {
        "job_id": job_id,
        "task": "demo.generate",
        "output_dir": f"jobs/{job_id}",
        "params": {"prompt": "a"},
        **fields,
    }


def test_model_choice_is_in_the_schema_without_being_required(tmp_path):
    engine = Engine(DemoWorker(), tmp_path)
    schema = engine.manifest().tasks[0].params_schema
    validator = Draft202012Validator(schema)
    validator.check_schema(schema)
    choice = schema["properties"]["model"]
    assert choice["default"] == "demo-model"
    assert choice["enum"] == ["demo-model", "demo-model-small"]
    assert choice["description"]
    assert validator.is_valid({"prompt": "a"})
    assert validator.is_valid({"prompt": "a", "model": "demo-model-small"})
    assert not validator.is_valid({"prompt": "a", "model": "unknown"})


def test_model_choice_is_stripped_and_switching_unloads_the_previous_model(tmp_path):
    class TrackedWorker(DemoWorker):
        def __init__(self):
            super().__init__(speed=0.02)
            self.moves = []

        def load(self, model: Model, job: Job) -> None:
            assert job.model == model
            self.moves.append(("load", model.id))
            super().load(model, job)

        def unload(self) -> None:
            self.moves.append(("unload",))
            super().unload()

    worker = TrackedWorker()
    engine = Engine(worker, tmp_path)
    for request, chosen in [
        (
            run_request("first", params={"prompt": "a", "model": "demo-model-small"}),
            "demo-model-small",
        ),
        (run_request("second", model="demo-model"), "demo-model"),
    ]:
        engine.run(request)
        engine._thread.join(5)
        status = engine.status()
        assert status.job.state == "succeeded", status.job.error
        assert status.job.model == status.job.result.metadata["model"] == chosen
        assert (status.model.id, status.model.placement) == (chosen, "gpu")
    assert worker.moves == [("load", "demo-model-small"), ("unload",), ("load", "demo-model")]


def test_unknown_or_malformed_model_is_refused_before_running(tmp_path):
    engine = Engine(DemoWorker(), tmp_path)
    for request in [
        run_request(model="nope"),
        run_request(params={"prompt": "a", "model": "nope"}),
        run_request(params={"prompt": "a", "model": None}),
    ]:
        with pytest.raises(ApiError) as rejected:
            engine.run(request)
        error = rejected.value
        assert (error.status, error.info.code) == (400, "invalid_params")
        assert "demo-model, demo-model-small" in error.info.message
    assert engine.status().job is None


def test_a_single_model_can_be_explicit_without_a_schema_property(tmp_path):
    class SingleModelWorker(DemoWorker):
        @task("demo.generate", title="Draw a demo picture", model="demo-model")
        def generate(self, params: GenerateParams, job: Job) -> Result:
            return super().generate(params, job)

    engine = Engine(SingleModelWorker(speed=0.02), tmp_path)
    assert "model" not in engine.manifest().tasks[0].params_schema["properties"]
    engine.run(run_request(params={"prompt": "a", "model": "demo-model"}))
    engine._thread.join(5)
    assert engine.status().job.state == "succeeded"


def test_the_default_model_must_be_one_of_the_alternatives():
    with pytest.raises(ValueError, match="default model 'other' must be listed"):
        task("demo.generate", title="Draw a demo picture", model="other", models=("demo-model",))


@dataclass
class LegacyParams:
    model: str


def test_a_legacy_task_can_still_take_model_as_a_file_parameter(tmp_path):
    class LegacyWorker(DemoWorker):
        @task("demo.generate", title="Read a mesh", model="demo-model")
        def generate(self, params: LegacyParams, job: Job) -> Result:
            return job.result(metadata={"source": params.model})

    engine = Engine(LegacyWorker(speed=0.02), tmp_path)
    engine.run(run_request(model="demo-model", params={"model": "previous.glb"}))
    engine._thread.join(5)
    job = engine.status().job
    assert job.state == "succeeded", job.error
    assert job.result.metadata["source"] == "previous.glb"


def test_a_model_that_stopped_on_its_own_is_reported_gone_and_loaded_again(tmp_path):
    # A model living in a child process can stop while the SDK counts it on the GPU (the judge's
    # llama-server after a cancellation): `model_gone` lets the worker say so.
    class ChildWorker(DemoWorker):
        def __init__(self):
            super().__init__(speed=0.02)
            self.loads = []
            self.gone = False

        def load(self, model: Model, job: Job) -> None:
            self.loads.append(model.id)
            self.gone = False
            super().load(model, job)

        def model_gone(self) -> bool:
            return self.gone

    worker = ChildWorker()
    engine = Engine(worker, tmp_path)
    engine.run(run_request("first"))
    engine._thread.join(5)
    assert engine.status().model.placement == "gpu"

    worker.gone = True
    assert (engine.status().model.placement, engine.status().model.id) == ("none", None)
    engine.run(run_request("second"))
    engine._thread.join(5)
    status = engine.status()
    assert status.job.state == "succeeded", status.job.error
    assert worker.loads == ["demo-model", "demo-model"]
    assert status.model.placement == "gpu"


def test_figures_that_hold_from_a_parameter_value_up_travel_in_the_manifest(tmp_path):
    larger = Need(
        "width", 1024, vram_mb=3000, ram_mb=4000, reduced_vram_mb=1500, reduced_ram_mb=4000
    )
    plain = Need("steps", 50, vram_mb=2000, ram_mb=2000)

    class GreedyWorker(DemoWorker):
        models = [replace(DemoWorker.models[0], needs=(larger, plain)), *DemoWorker.models[1:]]

    models = asdict(Engine(GreedyWorker(speed=0.02), tmp_path).manifest())["models"]
    assert models[0]["needs"] == [
        {
            "param": "width",
            "at_least": 1024,
            "memory": {"vram_mb": 3000, "ram_mb": 4000},
            "reduced_memory": {"vram_mb": 1500, "ram_mb": 4000},
        },
        {
            "param": "steps",
            "at_least": 50,
            "memory": {"vram_mb": 2000, "ram_mb": 2000},
            "reduced_memory": None,
        },
    ]
    # A model without such figures sends an empty list, which the control plane reads as none.
    assert models[1]["needs"] == []


def test_a_model_declared_with_positional_arguments_keeps_its_download_size():
    licence = DemoWorker.models[0].licence
    model = Model("m", "M", licence, 1000, 2000, 500, None, None, 1234)
    assert (model.download_mb, model.needs) == (1234, ())
