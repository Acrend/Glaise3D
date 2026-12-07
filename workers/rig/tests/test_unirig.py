"""Exercise model selection and UniRig's three stages without running a GPU tool."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import FakeTool, make_job, make_worker
from rigs import write_rig

from glaise_rig import unirig
from glaise_rig.measures import measure_rig
from glaise_worker import Cancelled
from glaise_worker.child import ChildFailed
from glaise_worker.engine import ApiError, Engine


class FakeUniRig:
    def __init__(self):
        self.calls = []
        self.skip = set()

    def run(self, command, folder, check, *, name, on_line, env):
        self.calls.append((command, folder))
        check()
        assert env["PATH"].split(":")[0] == str(unirig.TOOL_BIN)
        assert env["HF_HUB_OFFLINE"] == env["TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD"] == "1"
        assert (folder / "experiments").is_symlink()
        assert (folder / "facebook/opt-350m").is_symlink()
        assert (folder / "model.glb").is_file()
        mesh_flag = "--source" if command[1].endswith("merge.sh") else "--input"
        assert (folder / command[command.index(mesh_flag) + 1]).is_file()
        if (folder.name, Path(command[1]).stem) in self.skip:
            on_line("stage failed")
            on_line("done")
            return
        output = folder / command[command.index("--output") + 1]
        if output.suffix == ".glb":
            write_rig(output)
        else:
            output.write_bytes(b"FBX")


@pytest.fixture
def fake_unirig(monkeypatch, tmp_path):
    tool = FakeUniRig()
    files = unirig.Weights(tmp_path / "checkpoints", tmp_path / "opt")
    monkeypatch.setattr(unirig.child, "run", tool.run)
    return tool, files


def test_model_choice_switches_loaders_and_unloads_the_previous_model(
    tmp_path, model, worker, tool, fake_unirig, monkeypatch
):
    uni_tool, uni_files = fake_unirig
    events = []
    find_skin = worker._find_weights
    unload = worker.unload

    def load_skin(job):
        events.append(("load", job.model.id))
        assert worker._unirig_weights is None
        return find_skin(job)

    def load_unirig(job):
        events.append(("load", job.model.id))
        assert worker._weights is None
        return uni_files

    def release():
        events.append(("unload",))
        unload()

    monkeypatch.setattr(worker, "_find_weights", load_skin)
    monkeypatch.setattr(unirig, "ensure_weights", load_unirig)
    monkeypatch.setattr(worker, "unload", release)
    engine = Engine(worker, tmp_path)
    for number, (choice, expected) in enumerate(
        [
            ({}, "skintokens"),
            ({"model": "unirig"}, "unirig"),
            ({"model": "skintokens"}, "skintokens"),
        ]
    ):
        engine.run(
            {
                "job_id": f"rig-{number}",
                "output_dir": f"jobs/rig-{number}",
                "task": "rig.generate",
                "params": {"source_model": model, **choice},
            }
        )
        engine._thread.join(5)
        status = engine.status()
        assert status.job.state == "succeeded", status.job.error
        assert status.model.id == status.job.model == expected
        assert status.job.result.metadata["source_model"] == model
        assert status.job.result.metadata["bone_count"] == 3
        assert [a.role for a in status.job.result.artefacts] == ["rig", "fbx"]
    assert events == [
        ("load", "skintokens"),
        ("unload",),
        ("load", "unirig"),
        ("unload",),
        ("load", "skintokens"),
    ]
    assert [command[0] for command in tool.commands] == ["rig", "fbx", "fbx", "rig", "fbx"]
    assert [Path(command[1]).stem for command, _ in uni_tool.calls] == [
        "generate_skeleton",
        "generate_skin",
        "merge",
    ]
    assert all(not folder.exists() for _, folder in uni_tool.calls)


def test_unknown_model_is_rejected_before_loading(worker, tmp_path, model):
    engine = Engine(worker, tmp_path)
    with pytest.raises(ApiError, match="unknown model") as rejected:
        engine.run(
            {
                "job_id": "rig",
                "output_dir": "jobs/rig",
                "task": "rig.generate",
                "params": {"source_model": model, "model": "unknown"},
            }
        )
    assert rejected.value.info.code == "invalid_params"
    assert engine.status().job is None


def test_tries_use_separate_intermediates_and_increment_seed(tmp_path, model, fake_unirig):
    tool, files = fake_unirig
    tool.skip.add(("unirig-1", "generate_skin"))
    job, _ = make_job(tmp_path)
    source = (tmp_path / model).rename(tmp_path / "name with spaces.glb")
    rigs = unirig.draw(source, 2, 42, files, tmp_path, job)
    assert rigs == [tmp_path / "unirig-2/rig.glb"]
    assert [(Path(command[1]).stem, command[-1]) for command, _ in tool.calls] == [
        ("generate_skeleton", "42"),
        ("generate_skin", "42"),
        ("generate_skeleton", "43"),
        ("generate_skin", "43"),
        ("merge", "./rig.glb"),
    ]


def test_missing_stage_output_reports_log_tail(tmp_path, model, fake_unirig):
    tool, files = fake_unirig
    tool.skip.add(("unirig-1", "generate_skeleton"))
    job, _ = make_job(tmp_path)
    with pytest.raises(ChildFailed, match=r"produced no skeleton\.fbx\. stage failed"):
        unirig.draw(tmp_path / model, 1, 0, files, tmp_path, job)
    assert len(tool.calls) == 1


def test_cancellation_between_stages_stops_all_tries(tmp_path, model, fake_unirig, monkeypatch):
    tool, files = fake_unirig
    job, _ = make_job(tmp_path)

    def cancel_after_skeleton(*args, **kwargs):
        tool.run(*args, **kwargs)
        job._cancel.set()

    monkeypatch.setattr(unirig.child, "run", cancel_after_skeleton)
    with pytest.raises(Cancelled):
        unirig.draw(tmp_path / model, 2, 0, files, tmp_path, job)
    assert len(tool.calls) == 1


def test_the_rig_kept_among_the_tries_is_the_one_that_was_measured(tmp_path):
    # UniRig writes every try as `unirig-N/rig.glb`: the smoothed copies of two tries must not
    # overwrite one another, or the file kept is not the rig that was chosen.
    work = tmp_path / "work"
    first = write_rig(work / "unirig-1" / "rig.glb", bones=6, leak=0.05)
    second = write_rig(work / "unirig-2" / "rig.glb", bones=6, leak=0.45)
    worker = make_worker(tmp_path, FakeTool())
    job, _ = make_job(tmp_path)

    kept, _passes, scores = worker._choose([first, second], job)

    assert kept.score == min(scores)
    assert measure_rig(kept.path)["score"] == kept.score
