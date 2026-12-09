"""The worker with a fake tool: manifest, parameters, artefacts, metadata, cancellation."""

from __future__ import annotations

import threading

import pytest
from conftest import FakeTool, make_job, make_worker

from glaise_rig.worker import FBX_FILE, GLB_TYPE, RIG_FILE, GenerateParams, RigWorker
from glaise_worker import Cancelled, InvalidParams
from glaise_worker.engine import Engine
from glaise_worker.params import parse


def rig(worker, tmp_path, model, cancel=None, job_id="j", **params):
    """Call the method of the task with parsed parameters; the result and the progress seen."""
    job, seen = make_job(tmp_path, cancel, job_id)
    return worker.generate(parse(GenerateParams, {"source_model": model, **params}), job), seen


def test_the_manifest_names_the_worker_its_models_and_its_task(tmp_path):
    manifest = Engine(RigWorker(), tmp_path).manifest()
    assert manifest.name == "rig"
    assert [(m.id, m.role, m.licence.name, m.licence.commercial_use) for m in manifest.models] == [
        ("skintokens", "rig", "MIT", "allowed"),
        ("unirig", "rig", "MIT", "allowed"),
    ]
    (task,) = manifest.tasks
    assert (task.name, task.model) == ("rig.generate", "skintokens")
    assert task.models == ["skintokens", "unirig"]
    assert task.params_schema["required"] == ["source_model"]
    choice = task.params_schema["properties"]["model"]
    assert (choice["enum"], choice["default"]) == (["skintokens", "unirig"], "skintokens")
    tries = task.params_schema["properties"]["tries"]
    assert (tries["minimum"], tries["maximum"], tries["default"]) == (1, 3, 1)


def test_a_job_with_one_try_returns_two_artefacts_in_order(worker, tmp_path, model):
    result, _ = rig(worker, tmp_path, model)
    roles = [(a.role, a.media_type) for a in result.artefacts]
    assert roles == [("rig", GLB_TYPE), ("fbx", "application/octet-stream")]
    assert result.artefacts[0].path.endswith(RIG_FILE)
    assert result.artefacts[1].path.endswith(FBX_FILE)
    output_dir = tmp_path / "jobs" / "j"
    assert (output_dir / RIG_FILE).exists()
    assert (output_dir / FBX_FILE).exists()


def test_metadata_reports_bone_count_tries_seed_scores_and_measures(worker, tmp_path, model):
    result, _ = rig(worker, tmp_path, model)
    meta = result.metadata
    assert meta["bone_count"] == 3
    assert meta["tries"] == 1
    assert meta["source_model"] == model
    assert isinstance(meta["seed"], int)
    assert isinstance(meta["scores"], list) and len(meta["scores"]) == 1
    assert isinstance(meta["smoothing_passes"], int)
    assert isinstance(meta["measures"], dict)
    assert "score" in meta["measures"]


def test_three_tries_keep_the_best_rig(tmp_path, model):
    tool = FakeTool(leaks=(0.3, 0.0, 0.15))
    worker = make_worker(tmp_path, tool)
    result, _ = rig(worker, tmp_path, model, tries=3)
    meta = result.metadata
    assert meta["tries"] == 3
    assert len(meta["scores"]) == 3
    lowest = min(s for s in meta["scores"] if s is not None)
    assert meta["measures"]["score"] <= lowest


def test_a_seed_given_in_parameters_is_passed_to_the_tool(tmp_path, model):
    tool = FakeTool()
    worker = make_worker(tmp_path, tool)
    result, _ = rig(worker, tmp_path, model, seed=42)
    first_cmd = tool.commands[0]
    assert first_cmd[-1] == "42"
    assert result.metadata["seed"] == 42


def test_without_a_seed_the_seed_comes_from_the_job_id(worker, tmp_path, model):
    first, _ = rig(worker, tmp_path, model)
    again, _ = rig(worker, tmp_path, model)
    other, _ = rig(worker, tmp_path, model, job_id="other")
    assert first.metadata["seed"] == again.metadata["seed"]
    assert other.metadata["seed"] != first.metadata["seed"]


def test_tool_is_asked_for_rig_first_and_fbx_second_once_each(tmp_path, model):
    tool = FakeTool()
    worker = make_worker(tmp_path, tool)
    rig(worker, tmp_path, model, tries=2)
    assert tool.commands[0][0] == "rig"
    assert tool.commands[1][0] == "fbx"
    assert len(tool.commands) == 2


def test_skin_tokens_that_writes_nothing_raises_runtime_error(tmp_path, model):
    tool = FakeTool(leaks=())
    worker = make_worker(tmp_path, tool)
    with pytest.raises(RuntimeError, match="without writing a rig"):
        rig(worker, tmp_path, model)


def test_a_file_without_a_skeleton_is_not_a_rig(tmp_path, model, monkeypatch):
    tool = FakeTool()
    worker = make_worker(tmp_path, tool)
    # What SkinTokens is given back when it could not rig: the model, as it came.
    monkeypatch.setattr("conftest.write_rig", lambda path, leak=0.0: path.write_bytes(b"glTF"))
    with pytest.raises(RuntimeError, match="without a skeleton"):
        rig(worker, tmp_path, model)


def test_progress_goes_through_the_stages_in_order(worker, tmp_path, model):
    _, seen = rig(worker, tmp_path, model, tries=2)
    stages = list(dict.fromkeys(p.stage for p in seen))
    assert stages == ["rigging", "measuring", "writing"]
    assert seen[-1].fraction == 1.0


def test_the_weights_are_looked_for_once_when_the_model_was_loaded(tmp_path, model):
    asked = []
    worker = make_worker(tmp_path, FakeTool())
    find = worker._find_weights
    worker._find_weights = lambda job: asked.append(job.id) or find(job)
    job, seen = make_job(tmp_path, job_id="load")
    worker.load(worker.models[0], job)
    rig(worker, tmp_path, model)
    assert asked == ["load"]
    assert {p.stage for p in seen} == {"loading"}
    worker.park()
    worker.unload()


def test_a_cancelled_job_raises_cancelled_and_writes_no_rig(worker, tmp_path, model):
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(Cancelled):
        rig(worker, tmp_path, model, cancel=cancel)
    assert not (tmp_path / "jobs" / "j" / RIG_FILE).exists()


def test_a_model_parameter_pointing_outside_data_directory_is_refused(worker, tmp_path):
    with pytest.raises(InvalidParams, match="`source_model`"):
        rig(worker, tmp_path, "../outside.glb")
