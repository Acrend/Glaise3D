"""The clothes tasks with a fake Blender: requests, progress, artefacts, failures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import FakeTool, make_job

from glaise_animation import cloth
from glaise_animation.tools.cloth_motion import _rest_value
from glaise_animation.worker import AnimationWorker
from glaise_worker import InvalidParams, child
from glaise_worker.engine import Engine
from glaise_worker.params import parse


class FakeBlender:
    """Stands for the child process: reads the request, prints progress, writes the files."""

    def __init__(self, report=None, fail=False):
        self.report = report if report is not None else {"ok": True, "vertices": 10}
        self.fail = fail
        self.requests: list[dict] = []
        self.commands: list[list[str]] = []

    def __call__(self, command, cwd, check, *, name, on_line, env, timeout_s):
        self.commands.append(command)
        request = json.loads(Path(command[-1]).read_text())
        self.requests.append(request)
        on_line("GLAISE_PROGRESS 0.500 Cutting the garment to the body")
        on_line("a line Blender prints")
        check()
        for key in ("garment", "preview", "texture", "output"):
            if key in request:
                Path(request[key]).write_bytes(b"x")
        Path(request["report"]).write_text(json.dumps(self.report))
        if self.fail:
            raise child.ChildFailed("Blender ended with code 1")


def files(tmp_path):
    (tmp_path / "jobs" / "look").mkdir(parents=True)
    (tmp_path / "jobs" / "look" / "model.glb").write_bytes(b"glb")
    (tmp_path / "jobs" / "rig").mkdir(parents=True)
    (tmp_path / "jobs" / "rig" / "rig.glb").write_bytes(b"glb")
    (tmp_path / "jobs" / "clip").mkdir(parents=True)
    (tmp_path / "jobs" / "clip" / "animation.glb").write_bytes(b"glb")
    (tmp_path / "jobs" / "g1").mkdir(parents=True)
    (tmp_path / "jobs" / "g1" / "garment.blend").write_bytes(b"blend")


def worker_with(blender):
    return AnimationWorker(tool=FakeTool(), cloth_run=blender)


def test_the_manifest_offers_both_tasks_on_the_cpu_without_a_model(tmp_path):
    tasks = {task.name: task for task in Engine(AnimationWorker(), tmp_path).manifest().tasks}
    for name in ("cloth.garment", "cloth.simulate"):
        assert tasks[name].lane == "cpu"
        assert tasks[name].model is None
    assert tasks["cloth.nedo"].lane == "gpu"
    assert tasks["cloth.nedo"].params_schema == tasks["cloth.simulate"].params_schema
    garment = tasks["cloth.garment"].params_schema
    assert sorted(garment["required"]) == ["look", "rig", "slot"]
    assert garment["properties"]["slot"]["enum"] == ["upper", "lower", "back", "head"]
    assert garment["properties"]["roughness"]["maximum"] == 1.0
    simulate = tasks["cloth.simulate"].params_schema
    assert simulate["properties"]["garments"]["maxItems"] == cloth.MAX_GARMENTS


def test_a_garment_is_cut_with_its_settings_and_returns_three_files(tmp_path):
    files(tmp_path)
    blender = FakeBlender()
    job, seen = make_job(tmp_path, job_id="g2")
    params = parse(
        cloth.GarmentParams,
        {"look": "jobs/look/model.glb", "rig": "jobs/rig/rig.glb", "slot": "lower", "pleats": 8},
    )
    result = worker_with(blender).garment(params, job)
    (request,) = blender.requests
    assert request["command"] == "garment"
    assert request["slot"] == "lower"
    assert request["settings"]["pleats"] == 8
    assert "look" not in request["settings"]
    assert [a.role for a in result.artefacts] == ["model", "garment", "texture"]
    assert result.artefacts[0].path == "jobs/g2/dressed.glb"
    assert result.metadata["vertices"] == 10
    assert result.metadata["source_rig"] == "jobs/rig/rig.glb"
    labels = [p.label for p in seen]
    assert "Cutting the garment to the body" in labels


@pytest.mark.parametrize(
    ("source", "options"), [("clip/animation.glb", {}), ("rig/rig.glb", {"rest_preview": True})]
)
@pytest.mark.parametrize("method", ["blender", "nedo"])
def test_garments_are_simulated_on_a_clip_or_a_rest_rig(tmp_path, source, options, method):
    files(tmp_path)
    blender = FakeBlender({"ok": True, "frames": 48})
    job, _ = make_job(tmp_path, job_id="s1")
    params = parse(
        cloth.SimulateParams,
        {"animation": f"jobs/{source}", "garments": ["jobs/g1/garment.blend"], **options},
    )
    worker = worker_with(blender)
    run = worker.nedo if method == "nedo" else worker.simulate
    result = run(params, job)
    assert blender.requests[0]["method"] == method
    (request,) = blender.requests
    assert Path(request["garments"][0]).as_posix().endswith("jobs/g1/garment.blend")
    assert request["rest_preview"] == bool(options)
    assert Path(request["animation"]).as_posix().endswith(source)
    assert request["settle"] == 16
    assert [a.role for a in result.artefacts] == ["animation"]
    assert result.metadata["frames"] == 48


def test_a_garment_that_is_not_a_blend_file_is_refused(tmp_path):
    files(tmp_path)
    job, _ = make_job(tmp_path, job_id="s2")
    params = parse(
        cloth.SimulateParams,
        {"animation": "jobs/clip/animation.glb", "garments": ["jobs/look/model.glb"]},
    )
    with pytest.raises(InvalidParams, match="garments\\[0\\]"):
        worker_with(FakeBlender()).simulate(params, job)


def test_a_rig_that_is_not_a_body_is_invalid_params(tmp_path):
    files(tmp_path)
    blender = FakeBlender({"ok": False, "kind": "not_a_body", "message": "No pair of legs."})
    job, _ = make_job(tmp_path, job_id="g3")
    params = parse(
        cloth.GarmentParams,
        {"look": "jobs/look/model.glb", "rig": "jobs/rig/rig.glb", "slot": "head"},
    )
    with pytest.raises(InvalidParams, match="No pair of legs"):
        worker_with(blender).garment(params, job)


def test_a_crash_with_a_report_says_what_blender_said(tmp_path):
    files(tmp_path)
    blender = FakeBlender({"ok": False, "kind": "internal", "message": "boom"}, fail=True)
    job, _ = make_job(tmp_path, job_id="g4")
    params = parse(
        cloth.GarmentParams,
        {"look": "jobs/look/model.glb", "rig": "jobs/rig/rig.glb", "slot": "upper"},
    )
    with pytest.raises(RuntimeError, match="boom"):
        worker_with(blender).garment(params, job)


def test_the_script_and_its_modules_are_in_the_package():
    for name in ("cloth_run", "cloth_body", "cloth_patterns", "cloth_look", "collider_repair"):
        assert (cloth.TOOLS / f"{name}.py").is_file()


def test_pattern_preview_needs_no_look(tmp_path):
    files(tmp_path)
    blender = FakeBlender({"ok": True})
    job, _ = make_job(tmp_path, job_id="preview")
    spec = {"version": 1, "base": "pants"}
    params = parse(
        cloth.GarmentParams,
        {"look": "", "rig": "jobs/rig/rig.glb", "slot": "lower", "pattern": json.dumps(spec)},
    )
    worker_with(blender).garment(params, job)
    assert blender.requests[0]["settings"]["pattern"] == spec
    assert blender.requests[0]["look"] == ""


@pytest.mark.parametrize(
    "spec",
    [
        {"version": 2, "base": "pants"},
        {"version": 1, "base": "custom", "panels": []},
        {"version": 1, "base": "shirt", "sleeve": 7},
        {"version": 1, "base": "coat", "seams": [[0, 0, 1, 0]]},
    ],
)
def test_bad_patterns_rejected_before_blender(spec):
    with pytest.raises(InvalidParams):
        cloth.parse_pattern(json.dumps(spec))


def test_a_hat_cannot_be_cut_in_the_lower_body_library(tmp_path):
    blender = FakeBlender()
    job, _ = make_job(tmp_path, job_id="invalid-slot")
    params = cloth.GarmentParams(
        look="", rig="missing.glb", slot="lower", pattern='{"version":1,"base":"hat"}'
    )
    with pytest.raises(InvalidParams, match="hat cut belongs to head"):
        worker_with(blender).garment(params, job)
    assert not blender.requests


@pytest.mark.parametrize("w", [-1.0, -0.963, -0.952, 0.952, 1.0])
def test_settling_a_thigh_takes_the_short_rotation(w):
    # The same pose can be encoded by q or -q. At the midpoint of the warm-up
    # a bent thigh should be halfway to its first pose, never pointing upwards.
    path = 'pose.bones["thigh"].rotation_quaternion'
    x = (1 - w * w) ** 0.5
    mid_w = (w + _rest_value(path, 0, w)) / 2
    mid_x = (x + _rest_value(path, 1, x)) / 2
    norm_squared = mid_w**2 + mid_x**2
    assert norm_squared > 0
    assert (mid_w**2 - mid_x**2) / norm_squared == pytest.approx(abs(w))
