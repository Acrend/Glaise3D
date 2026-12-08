"""The worker with a fake pipeline: parameters, results, memory operations, cancellation."""

from __future__ import annotations

import threading

import pytest
from conftest import FakeBackend, make_job
from PIL import Image

from glaise_image import flux3
from glaise_image.prompts import OBJECT_SUFFIX
from glaise_image.worker import STEPS, GenerateParams, ImageWorker, choose_placement
from glaise_worker import Cancelled, InvalidParams
from glaise_worker.params import json_schema, parse


def generate(worker, tmp_path, cancel=None, **params):
    job, seen = make_job(tmp_path, cancel)
    values = parse(GenerateParams, {"prompt": "a teapot", **params})
    worker.load(worker.models[0], job)
    return worker.generate(values, job), job, seen


def test_the_schema_asks_only_for_the_prompt():
    schema = json_schema(GenerateParams)
    assert schema["required"] == ["prompt"]
    assert "default" not in schema["properties"]["width"]  # absent, the framing chooses
    assert schema["properties"]["height"]["maximum"] == 2048
    assert schema["properties"]["framing"]["default"] == "auto"


@pytest.mark.parametrize("bad", [{"width": 255}, {"height": 2049}, {"seed": -1}, {"prompt": ""}])
def test_values_out_of_bounds_are_refused_by_the_sdk_checks(bad):
    with pytest.raises(InvalidParams):
        parse(GenerateParams, {"prompt": "a", **bad})


@pytest.mark.parametrize("field", ["width", "height"])
def test_a_size_that_is_not_a_multiple_of_16_is_refused_before_the_job_starts(field):
    with pytest.raises(InvalidParams, match=f"`{field}` must be a multiple of 16"):
        parse(GenerateParams, {"prompt": "a", field: 1000})


def test_a_png_in_rgb_is_written_and_listed_with_its_size(worker, tmp_path):
    result, _, _ = generate(worker, tmp_path, width=512, height=256, seed=7)
    [artefact] = result.artefacts
    assert (artefact.role, artefact.media_type) == ("image", "image/png")
    file = tmp_path / artefact.path
    assert artefact.bytes == file.stat().st_size > 0
    with Image.open(file) as image:
        assert (image.format, image.mode, image.size) == ("PNG", "RGB", (512, 256))


def test_the_seed_is_reported_and_used(worker, backend, tmp_path):
    result, _, _ = generate(worker, tmp_path, seed=7)
    assert result.metadata == {
        "seed": 7,
        "width": 1024,
        "height": 1024,
        "steps": STEPS,
        "prompt_sent": "a teapot. " + OBJECT_SUFFIX,
        "framing": "object",
    }
    assert backend.seeds == [7]


def test_an_absent_seed_is_drawn_and_the_one_reported_is_the_one_used(worker, backend, tmp_path):
    first, _, _ = generate(worker, tmp_path)
    seed = first.metadata["seed"]
    assert 0 <= seed <= 4294967295 and backend.seeds == [seed]
    drawn = {generate(worker, tmp_path)[0].metadata["seed"] for _ in range(5)}
    assert len(drawn) > 1


def test_four_steps_without_guidance_boost(worker, backend, tmp_path):
    generate(worker, tmp_path)
    call = backend.pipeline.calls[0]
    assert (call["num_inference_steps"], call["guidance_scale"]) == (4, 1.0)


def test_progress_goes_from_encoding_to_sampling_with_steps(worker, tmp_path):
    _, _, seen = generate(worker, tmp_path)
    stages = [p.stage for p in seen if p.stage in ("encoding", "sampling")]
    assert stages == ["encoding"] + ["sampling"] * STEPS
    sampling = [p for p in seen if p.stage == "sampling"]
    assert [(p.step, p.total) for p in sampling] == [(n, STEPS) for n in range(1, STEPS + 1)]
    fractions = [p.fraction for p in seen]
    assert fractions == sorted(fractions)


def test_a_cancellation_stops_the_run_between_steps(worker, backend, tmp_path):
    cancel = threading.Event()
    job, seen = make_job(tmp_path, cancel)
    worker.load(worker.models[0], job)

    original = job.progress

    def progress(stage, *args, **kwargs):
        if stage == "sampling" and kwargs.get("step") == 2:
            cancel.set()  # the control plane asks to stop during step 2
        original(stage, *args, **kwargs)

    job.progress = progress
    with pytest.raises(Cancelled):
        worker.generate(parse(GenerateParams, {"prompt": "x"}), job)
    assert [p.step for p in seen if p.stage == "sampling"] == [1, 2]
    assert not (job.output_dir / "image.png").exists()


# ─── Placement and memory operations ───────────────────────────────────────────────────────────


def test_placement_when_it_fits_does_not_fit_or_the_budget_is_smaller():
    def place(weights_mb: int, usable_vram_mb: int, largest_mb: int = 6000) -> str:
        return choose_placement(weights_mb, largest_mb, usable_vram_mb)

    assert place(8000, 24000) == "gpu"
    assert place(8000, 13120) == "gpu"  # exactly weights + 5 GiB
    assert place(8000, 13119) == "offload"
    assert place(16000, 12000) == "offload"
    # The largest part and its margin no longer fit: its layers take turns.
    assert place(16000, 7536) == "offload"
    assert place(16000, 7535) == "sequential"
    assert place(16000, 0) == "sequential"


def test_the_usable_vram_is_the_smaller_of_the_budget_and_the_free_memory(tmp_path):
    for budget, free, expected in [
        (None, 20000, "gpu"),
        (9000, 20000, "sequential"),
        (20000, 9000, "sequential"),
        (10000, 20000, "offload"),
    ]:
        backend = FakeBackend(free_vram_mb=free)
        worker = ImageWorker(backend=backend, find_weights=lambda job: tmp_path)
        worker.vram_budget_mb = budget
        worker.load(worker.models[0], make_job(tmp_path)[0])
        assert backend.pipeline.moves == (["cuda"] if expected == "gpu" else [expected])


def test_park_then_load_again_reads_the_disk_once(worker, backend, tmp_path):
    job, _ = make_job(tmp_path)
    worker.load(worker.models[0], job)
    worker.park()
    worker.load(worker.models[0], job)
    assert len(backend.opened) == 1
    assert backend.pipeline.moves == ["cuda", "cpu", "cuda"]
    assert backend.cache_emptied == 1


def test_parking_an_offloaded_model_removes_the_hooks_first(tmp_path):
    backend = FakeBackend(free_vram_mb=10000)
    worker = ImageWorker(backend=backend, find_weights=lambda job: tmp_path)
    worker.load(worker.models[0], make_job(tmp_path)[0])
    worker.park()
    assert backend.pipeline.hooks_removed == 1
    assert backend.pipeline.moves == ["offload", "cpu"]


def test_unload_drops_the_pipeline_and_its_hooks(worker, backend, tmp_path):
    worker.load(worker.models[0], make_job(tmp_path)[0])
    pipe = backend.pipeline
    component = pipe.transformer
    worker.unload()
    assert worker._pipe is None
    assert pipe.transformer is None and component._forward_pre_hooks == {}
    worker.unload()  # allowed when nothing is loaded
    worker.load(worker.models[0], make_job(tmp_path)[0])
    assert len(backend.opened) == 2  # it was read from disk again


class FakeTurn:
    """Stands for the hook of one FLUX 3 stage: records leaving the GPU and being removed."""

    def __init__(self, name: str, log: list[str]) -> None:
        self.name = name
        self.log = log

    def offload(self) -> None:
        self.log.append(f"{self.name} offload")

    def remove(self) -> None:
        self.log.append(f"{self.name} remove")


class FakeStages:
    """Stands for the modular pipeline: its components and what `unload_components` was given."""

    def __init__(self) -> None:
        for name in flux3.PRETRAINED_COMPONENTS:
            setattr(self, name, object())
        self.unloaded: list[str] = []

    def unload_components(self, names: list[str]) -> None:
        self.unloaded = list(names)


def test_a_flux3_pipeline_parks_then_unloads(tmp_path):
    log: list[str] = []
    stages = FakeStages()
    pipe = flux3.ModularImagePipeline(stages)
    pipe.hooks = [FakeTurn("encoder", log), FakeTurn("transformer", log)]
    worker = ImageWorker(backend=FakeBackend(), find_weights=lambda job: tmp_path)
    worker._pipe, worker._on_gpu = pipe, True

    worker.park()
    assert log == [
        "transformer offload",
        "transformer remove",
        "encoder offload",
        "encoder remove",
    ]
    assert pipe.hooks == [] and worker._pipe is pipe and not worker._on_gpu

    pipe.hooks = [FakeTurn("encoder", log)]  # placed again by the next load
    worker.unload()
    assert log[-2:] == ["encoder offload", "encoder remove"]
    assert stages.unloaded == list(flux3.PRETRAINED_COMPONENTS)
    assert worker._pipe is None


def test_vram_figures_come_from_the_backend(worker, backend):
    assert worker.vram_used_mb() == 1234
    worker.reset_vram_peak()
    assert backend.peak_resets == 1 and worker.vram_peak_mb() == 4321


def test_the_manifest_needs_no_torch():
    import sys

    assert "torch" not in sys.modules and "diffusers" not in sys.modules
    assert ImageWorker().models[0].id == "flux-2-klein-4b"
