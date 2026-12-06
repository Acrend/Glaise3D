"""Cutout selection uses only the requested weights and releases the previous network."""

from __future__ import annotations

import weakref

import pytest
from conftest import make_job

from glaise_shape import cutout, weights
from glaise_shape.worker import GenerateParams
from glaise_worker import InvalidParams, ModelMissing
from glaise_worker.params import json_schema, parse


def test_cutout_is_independent_of_the_shape_model():
    properties = json_schema(GenerateParams)["properties"]
    assert properties["cutout"]["enum"] == ["birefnet", "rmbg-2.0"]
    assert properties["cutout"]["default"] == "birefnet"
    with pytest.raises(InvalidParams, match="cutout"):
        parse(GenerateParams, {"image": "input.png", "cutout": "unknown"})


def test_switching_cutout_loads_the_requested_weights_and_drops_the_previous_network(
    tmp_path, monkeypatch
):
    class Network:
        pass

    opened = []

    def read(folder):
        assert not opened or opened[-1][1]() is None
        network = Network()
        opened.append((folder, weakref.ref(network)))
        return network

    def ensure(job, repos):
        assert repos == cutout.BIREFNET.repos
        return [tmp_path / "birefnet"]

    monkeypatch.setattr(cutout, "ensure_repos", ensure)
    monkeypatch.setattr(cutout, "_rmbg_folder", lambda: tmp_path / "rmbg")
    monkeypatch.setattr(cutout, "_read_network", read)
    monkeypatch.setattr(cutout, "cut_birefnet", lambda network, picture: "birefnet mask")
    monkeypatch.setattr(cutout, "cut_rmbg", lambda network, picture: "rmbg mask")
    job, _ = make_job(tmp_path)
    models = cutout.Cutouts()
    assert models.cut("birefnet", object(), job) == "birefnet mask"
    assert models.cut("birefnet", object(), job) == "birefnet mask"
    assert models.cut("rmbg-2.0", object(), job) == "rmbg mask"
    assert models.cut("birefnet", object(), job) == "birefnet mask"
    assert [folder.name for folder, _ in opened] == ["birefnet", "rmbg", "birefnet"]


def test_rmbg_requires_a_download_from_models_or_a_pinned_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    (repo,) = cutout.RMBG.repos
    assert repo.access_url and cutout.RMBG.licence.commercial_use == "forbidden"

    with pytest.raises(ModelMissing, match="Models window"):
        cutout.Cutouts().load("rmbg-2.0", make_job(tmp_path)[0])

    folder = weights.weights.snapshot_dir(repo, repo.revision)
    folder.mkdir(parents=True)
    for name in repo.files:
        (folder / name).write_bytes(b"fixture")
    assert cutout._rmbg_folder() == folder
