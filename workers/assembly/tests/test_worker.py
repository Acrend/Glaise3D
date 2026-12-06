"""The two tasks as the control plane sees them: parameters, artefacts, metadata."""

from __future__ import annotations

import json

import numpy as np
import pytest
import trimesh
from conftest import make_job, relative

from glaise_assembly.matrix import compose
from glaise_assembly.worker import AssemblyWorker, MergeParams, PlaceParams
from glaise_worker import InvalidParams
from glaise_worker.params import parse


@pytest.fixture
def worker() -> AssemblyWorker:
    return AssemblyWorker()


def test_both_tasks_run_on_the_cpu_without_a_model(worker):
    tasks = {t.name: t for t in worker.tasks()}
    assert set(tasks) == {"assembly.place", "assembly.merge"}
    for spec in tasks.values():
        assert spec.lane == "cpu" and spec.model is None
    pieces = tasks["assembly.place"].schema()["properties"]["pieces"]
    assert pieces["minItems"] == 1 and pieces["maxItems"] == 12
    assert pieces["items"]["required"] == ["id", "model", "role"]
    merge_pieces = tasks["assembly.merge"].schema()["properties"]["pieces"]
    assert merge_pieces["minItems"] == 2
    assert merge_pieces["items"]["properties"]["matrix"]["minItems"] == 16
    assert tasks["assembly.merge"].schema()["properties"]["atlas"]["default"] == 4096


def test_place_writes_the_placement_with_mirrored_twins(worker, files, data_dir):
    params = parse(
        PlaceParams,
        {
            "master": relative(files, "master", data_dir),
            "master_cutout": relative(files, "master", data_dir),
            "pieces": [
                {"id": "b", "model": relative(files, "body", data_dir), "role": "body"},
                {"id": "h", "model": relative(files, "head_hair", data_dir), "role": "head_hair"},
                {"id": "a", "model": relative(files, "arm", data_dir), "role": "arm"},
            ],
        },
    )
    job, seen = make_job(data_dir, "place")
    result = worker.place(params, job)
    [artefact] = result.artefacts
    assert (artefact.role, artefact.media_type) == ("placement", "application/json")
    placement = json.loads((data_dir / artefact.path).read_text())
    entries = placement["pieces"]
    assert [(e["id"], e["mirror"]) for e in entries] == [
        ("b", False),
        ("h", False),
        ("a", False),
        ("a", True),
    ]
    arm, twin = entries[2], entries[3]
    assert twin["position"] == [-arm["position"][0], *arm["position"][1:]]
    for entry in entries:
        matrix = np.asarray(entry["matrix"]).reshape(4, 4)
        expected = compose(entry["position"], entry["rotation"], entry["scale"], entry["mirror"])
        assert matrix == pytest.approx(expected)
        assert entry["note"]
    assert np.linalg.det(np.asarray(twin["matrix"]).reshape(4, 4)[:3, :3]) < 0
    assert placement["fit"]["head_method"] == "image"
    assert placement["fit"]["image"][0]["iou"] > 0.3
    assert result.metadata["pieces"] == 3 and result.metadata["method"] == "image"
    assert result.metadata["seconds"] >= 0
    assert seen[-1].fraction == 1.0


def test_place_with_the_one_block_model_records_its_measures(worker, files, data_dir):
    params = parse(
        PlaceParams,
        {
            "master": relative(files, "master", data_dir),
            "block": relative(files, "block", data_dir),
            "pieces": [
                {"id": "b", "model": relative(files, "body", data_dir), "role": "body"},
                {"id": "h", "model": relative(files, "head_hair", data_dir), "role": "head_hair"},
            ],
        },
    )
    job, _ = make_job(data_dir, "place-block")
    result = worker.place(params, job)
    fit = json.loads((data_dir / result.artefacts[0].path).read_text())["fit"]
    assert fit["head_method"] == "block" and result.metadata["method"] == "block"
    assert fit["block"]["body"]["front_iou"] > 0.75
    assert fit["block"]["head"]["sizes_agree"] is True


def test_merge_writes_one_model(worker, files, data_dir):
    params = parse(
        MergeParams,
        {
            "master": relative(files, "master", data_dir),
            "atlas": 1024,
            "pieces": [
                {"model": relative(files, "body", data_dir)},
                {
                    "model": relative(files, "arm", data_dir),
                    "matrix": [
                        float(x) for x in compose([0.3, 0.6, 0], [0, 0, 5], 0.4, True).reshape(16)
                    ],
                    "role": "arm",
                },
            ],
        },
    )
    job, _ = make_job(data_dir, "merge")
    result = worker.merge(params, job)
    artefact, views = result.artefacts
    assert (views.role, views.media_type) == ("views", "image/png")
    assert views.path == "jobs/merge/views.png"
    assert (artefact.role, artefact.media_type, artefact.path) == (
        "model",
        "model/gltf-binary",
        "jobs/merge/model.glb",
    )
    model = trimesh.load(data_dir / artefact.path, force="scene", process=False)
    assert len(model.geometry) == 1
    meta = result.metadata
    assert meta["pieces"] == 2 and meta["atlas"] == 1024 and sum(meta["bands"]) == 1024
    assert meta["faces"] == len(next(iter(model.geometry.values())).faces)
    assert {"vertices", "seconds"} <= set(meta)


def test_paths_inside_pieces_are_checked_like_the_others(worker, files, data_dir):
    params = parse(
        MergeParams,
        {
            "master": relative(files, "master", data_dir),
            "pieces": [
                {"model": relative(files, "body", data_dir)},
                {"model": "../outside.glb"},
            ],
        },
    )
    job, _ = make_job(data_dir, "outside")
    with pytest.raises(InvalidParams, match=r"`pieces\[1\]\.model`"):
        worker.merge(params, job)


def test_a_flat_matrix_is_refused(worker, files, data_dir):
    flat = [1.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    params = parse(
        MergeParams,
        {
            "master": relative(files, "master", data_dir),
            "pieces": [
                {"model": relative(files, "body", data_dir)},
                {"model": relative(files, "arm", data_dir), "matrix": flat},
            ],
        },
    )
    job, _ = make_job(data_dir, "flat")
    with pytest.raises(InvalidParams, match=r"pieces\[1\]\.matrix"):
        worker.merge(params, job)


@pytest.mark.parametrize(
    ("data", "field_name"),
    [
        ({"master": "m.png", "pieces": []}, "pieces"),
        (
            {"master": "m.png", "pieces": [{"id": "x", "model": "a.glb", "role": "tail"}]},
            "pieces[0].role",
        ),
        (
            {
                "master": "m.png",
                "pieces": [{"id": "x", "model": "a.glb", "role": "hair", "key": "red"}],
            },
            "pieces[0].key",
        ),
        ({"pieces": [{"id": "x", "model": "a.glb", "role": "body"}]}, "master"),
    ],
)
def test_place_parameters_are_checked(data, field_name):
    with pytest.raises(InvalidParams) as raised:
        parse(PlaceParams, data)
    assert f"`{field_name}`" in str(raised.value)


def test_merge_needs_two_pieces_and_a_whole_matrix():
    with pytest.raises(InvalidParams, match="`pieces`"):
        parse(MergeParams, {"master": "m.png", "pieces": [{"model": "a.glb"}]})
    with pytest.raises(InvalidParams, match=r"`pieces\[0\]\.matrix`"):
        parse(
            MergeParams,
            {"master": "m.png", "pieces": [{"model": "a", "matrix": [1.0]}, {"model": "b"}]},
        )
    with pytest.raises(InvalidParams, match="`atlas`"):
        parse(
            MergeParams,
            {"master": "m.png", "pieces": [{"model": "a"}, {"model": "b"}], "atlas": 512},
        )
