"""The animation worker with a fake tool: manifest, parameters, artefacts, metadata."""

from __future__ import annotations

import threading

import pytest
from conftest import FakeTool, make_job, make_worker
from rigs import write_rig

from glaise_animation.measures import clip_score
from glaise_animation.weights import Weights
from glaise_animation.worker import MAX_SEED, AnimationParams, AnimationWorker
from glaise_worker import Cancelled, InvalidParams, ModelMissing
from glaise_worker.engine import Engine
from glaise_worker.params import parse


def animate(worker, tmp_path, rig, cancel=None, job_id="j", **params):
    """Run the task as the SDK would; returns the result and the progress seen."""
    job, seen = make_job(tmp_path, cancel, job_id)
    params = {"rig": rig, "prompt": "waves", **params}
    return worker.animate(parse(AnimationParams, params), job), seen


def test_the_manifest_names_the_worker_its_model_and_its_task(tmp_path):
    manifest = Engine(AnimationWorker(), tmp_path).manifest()
    assert manifest.name == "animation"
    assert [(m.id, m.licence.name, m.licence.commercial_use) for m in manifest.models] == [
        ("unimate", "CC BY-NC 4.0", "forbidden")
    ]
    tasks = {task.name: task for task in manifest.tasks}
    assert sorted(tasks) == ["animation.generate", "cloth.garment", "cloth.nedo", "cloth.simulate"]
    task = tasks["animation.generate"]
    assert (task.name, task.model) == ("animation.generate", "unimate")
    assert sorted(task.params_schema["required"]) == ["prompt", "rig"]
    tries = task.params_schema["properties"]["tries"]
    assert (tries["minimum"], tries["maximum"], tries["default"]) == (1, 4, 1)
    download = task.params_schema["properties"]["download"]
    assert download["default"] is False
    prompt = task.params_schema["properties"]["prompt"]
    assert (prompt["minLength"], prompt["maxLength"]) == (1, 500)


def test_a_job_returns_two_artefacts_in_order(worker, tmp_path, rig):
    result, _ = animate(worker, tmp_path, rig)
    roles = [(a.role, a.media_type) for a in result.artefacts]
    assert roles == [("animation", "model/gltf-binary"), ("fbx", "application/octet-stream")]
    assert result.artefacts[0].path.endswith("animation.glb")
    assert result.artefacts[1].path.endswith("animation.fbx")
    output_dir = tmp_path / "jobs" / "j"
    assert (output_dir / "animation.glb").exists()
    assert (output_dir / "animation.fbx").exists()


def test_metadata_reports_duration_bones_tries_seed_scores_and_measures(worker, tmp_path, rig):
    result, _ = animate(worker, tmp_path, rig)
    meta = result.metadata
    assert meta["duration_s"] == 1.0
    assert meta["bone_count"] == 3
    assert meta["tries"] == 1
    assert meta["loop"] is False
    assert meta["source_rig"] == rig
    assert isinstance(meta["seed"], int)
    assert isinstance(meta["scores"], list) and len(meta["scores"]) == 1
    assert isinstance(meta["measures"], dict)
    assert "amplitude" in meta["measures"]
    assert "bones_merged" not in meta


def test_a_plain_job_runs_prepare_sample_bake_fbx_in_order(worker, tmp_path, rig):
    animate(worker, tmp_path, rig)
    assert worker._tool.steps() == ["prepare", "prepare", "sample", "bake", "fbx"]
    assert worker._tool.commands[0][4] == ""
    assert worker._tool.commands[1][4].endswith("annotation.json")
    bake_name = worker._tool.names[worker._tool.steps().index("bake")]
    fbx_name = worker._tool.names[worker._tool.steps().index("fbx")]
    assert bake_name == "Blender"
    assert fbx_name == "The FBX export"


def test_the_sample_command_carries_the_sentence_the_tries_and_the_seed(tmp_path, rig):
    tool = FakeTool()
    worker = make_worker(tool)
    animate(worker, tmp_path, rig, prompt="jumps", tries=3, seed=42)
    sample_cmd = next(c for c in tool.commands if c[0] == "sample")
    assert sample_cmd[3] == "jumps"
    assert sample_cmd[4] == "3"
    assert sample_cmd[5] == "42"
    assert sample_cmd[7] == ""


def test_without_a_seed_the_seed_comes_from_the_job_id(tmp_path, rig):
    folder_a = tmp_path / "a"
    folder_b = tmp_path / "b"
    write_rig(folder_a / "jobs" / "source" / "rig.glb")
    write_rig(folder_b / "jobs" / "source" / "rig.glb")
    rel = "jobs/source/rig.glb"
    first, _ = animate(make_worker(FakeTool()), folder_a, rel, job_id="j")
    again, _ = animate(make_worker(FakeTool()), folder_a, rel, job_id="j")
    other, _ = animate(make_worker(FakeTool()), folder_b, rel, job_id="other")
    assert first.metadata["seed"] == again.metadata["seed"]
    assert other.metadata["seed"] != first.metadata["seed"]


def test_several_clips_keep_the_best_one(tmp_path, rig):
    tool = FakeTool(clips=[[{"sway": 1.5}, {"sway": 0.6}, {"sway": 0.6, "leak": 0.3}]])
    worker = make_worker(tool)
    result, _ = animate(worker, tmp_path, rig, tries=3)
    meta = result.metadata
    assert meta["tries"] == 3
    assert len(meta["scores"]) == 3
    assert clip_score(meta["measures"], "waves") == min(meta["scores"])


def test_a_stuck_movement_is_drawn_again_with_a_stronger_guidance(tmp_path, rig):
    tool = FakeTool(clips=[[{"sway": 0.02}], [{"sway": 0.6}]])
    worker = make_worker(tool)
    result, _ = animate(worker, tmp_path, rig, prompt="dances")
    assert tool.steps() == ["prepare", "prepare", "sample", "bake", "sample", "bake", "fbx"]
    samples = [c for c in tool.commands if c[0] == "sample"]
    assert samples[1][7] == "9.0"
    assert samples[1][5] != samples[0][5]
    meta = result.metadata
    assert meta["tries"] == 2
    assert meta["measures"]["amplitude"] > 0.08


def test_the_second_batch_keeps_its_seed_in_the_range_unimate_takes(tmp_path, rig):
    tool = FakeTool(clips=[[{"sway": 0.02}], [{"sway": 0.6}]])
    animate(make_worker(tool), tmp_path, rig, prompt="dances", seed=MAX_SEED)
    seeds = [int(c[5]) for c in tool.commands if c[0] == "sample"]
    assert seeds == [MAX_SEED, 0]


def test_no_second_batch_when_the_sentence_asks_for_stillness(tmp_path, rig):
    tool = FakeTool(clips=[[{"sway": 0.02}], [{"sway": 0.6}]])
    worker = make_worker(tool)
    animate(worker, tmp_path, rig, prompt="stands still")
    assert tool.steps().count("sample") == 1


def test_consent_to_the_download_is_passed_to_find_weights(tmp_path, rig):
    asked = []

    def find(job, download):
        asked.append(download)
        return Weights(tmp_path / "run", tmp_path / "t5")

    tool = FakeTool()
    worker = make_worker(tool, find_weights=find)
    animate(worker, tmp_path, rig)
    assert asked == [False]
    animate(worker, tmp_path, rig, download=True)
    assert asked == [False, True]


def test_model_missing_propagates_and_no_command_is_run(tmp_path, rig):
    def find(job, download):
        raise ModelMissing("not here")

    tool = FakeTool()
    worker = make_worker(tool, find_weights=find)
    with pytest.raises(ModelMissing):
        animate(worker, tmp_path, rig)
    assert tool.commands == []


def test_load_park_unload_do_nothing(tmp_path, rig):
    called = []

    def find(job, download):
        called.append(True)
        return Weights(tmp_path / "run", tmp_path / "t5")

    tool = FakeTool()
    worker = make_worker(tool, find_weights=find)
    job, seen = make_job(tmp_path)
    worker.load(worker.models[0], job)
    assert called == []
    assert seen == []
    worker.park()
    worker.unload()


def test_a_skeleton_unimate_cannot_animate_raises_runtime_error(tmp_path, rig):
    tool = FakeTool(fits=False)
    worker = make_worker(tool)
    with pytest.raises(RuntimeError, match="joints"):
        animate(worker, tmp_path, rig)
    assert "sample" not in tool.steps()


def test_unimate_writing_no_clip_raises_runtime_error(tmp_path, rig):
    tool = FakeTool(clips=[[]])
    worker = make_worker(tool)
    with pytest.raises(RuntimeError, match="without writing a clip"):
        animate(worker, tmp_path, rig)


def test_a_rig_with_more_than_68_bones_is_reduced_first(tmp_path):
    write_rig(tmp_path / "jobs" / "source" / "rig.glb", bones=72)
    tool = FakeTool(bones=3)
    worker = make_worker(tool)
    result, _ = animate(worker, tmp_path, "jobs/source/rig.glb")
    assert result.metadata["bones_merged"] == 4


def test_cancelling_during_the_sample_step_raises_cancelled(tmp_path, rig):
    cancel = threading.Event()
    tool = FakeTool()
    tool.during = lambda command: cancel.set() if command[0] == "sample" else None
    worker = make_worker(tool)
    with pytest.raises(Cancelled):
        animate(worker, tmp_path, rig, cancel=cancel)
    assert not (tmp_path / "jobs" / "j" / "animation.glb").exists()
    assert tool.steps()[-1] == "sample"


def test_a_rig_outside_the_data_directory_is_refused(worker, tmp_path):
    with pytest.raises(InvalidParams):
        animate(worker, tmp_path, "../outside.glb")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"tries": 5},
        {"tries": 0},
        {"prompt": ""},
        {"prompt": "x" * 501},
    ],
)
def test_invalid_parameters_are_refused(worker, tmp_path, rig, kwargs):
    with pytest.raises(InvalidParams):
        animate(worker, tmp_path, rig, **kwargs)


def test_progress_goes_through_the_stages_in_order(worker, tmp_path, rig):
    _, seen = animate(worker, tmp_path, rig)
    stages = list(dict.fromkeys(p.stage for p in seen))
    assert stages == ["preparing", "animating", "baking", "measuring", "writing"]
    fractions = [p.fraction for p in seen]
    assert all(fractions[i] <= fractions[i + 1] for i in range(len(fractions) - 1))
    assert seen[-1].fraction == 1.0


def test_loop_true_is_reported_in_metadata(worker, tmp_path, rig):
    result, _ = animate(worker, tmp_path, rig, loop=True)
    assert result.metadata["loop"] is True
