"""Each 3D engine is loaded by its own backend and weights lookup; unknown ones are refused."""

from __future__ import annotations

from dataclasses import replace

import pytest
from conftest import FakeBackend, make_job

from glaise_shape import pixal
from glaise_shape.worker import INT8_ID, MODEL_ID
from glaise_worker import InvalidParams
from glaise_worker.engine import Engine
from glaise_worker.protocol import MemoryNeed


def _model(worker, model_id):
    return next(model for model in worker.models if model.id == model_id)


def test_pixal_is_loaded_by_its_own_backend_and_weights(worker, folders, tmp_path):
    pixal_backend = FakeBackend()
    looked_up = []

    def find_pixal_weights(job):
        looked_up.append(1)
        return folders

    worker._backends[pixal.PIXAL_ID] = (pixal_backend, find_pixal_weights)
    job, _ = make_job(tmp_path)

    worker.load(_model(worker, pixal.PIXAL_ID), job)

    assert looked_up == [1]
    assert pixal_backend.opened == [folders]
    assert worker.backend is pixal_backend
    assert worker.backend is not worker._backends[MODEL_ID][0]


def test_switching_engine_unloads_the_previous_one_first(worker, folders, backend, tmp_path):
    pixal_backend = FakeBackend()
    worker._backends[pixal.PIXAL_ID] = (pixal_backend, lambda job: folders)
    job, _ = make_job(tmp_path)

    worker.load(_model(worker, MODEL_ID), job)
    worker.unload()
    worker.load(_model(worker, pixal.PIXAL_ID), job)

    assert backend.moves[-1] == "ram"
    assert len(backend.opened) == 1
    assert len(pixal_backend.opened) == 1


def test_an_unknown_engine_is_refused(worker, tmp_path):
    job, _ = make_job(tmp_path)
    unknown = replace(_model(worker, MODEL_ID), id="other")
    with pytest.raises(InvalidParams, match="Unknown shape model"):
        worker.load(unknown, job)


def test_pixal_declares_what_the_models_window_needs():
    model = pixal.PIXAL
    assert model.role == "shape"
    repos = {repo.id: repo for repo in model.repos}
    assert repos["Comfy-Org/Pixal3D"].files == ("diffusion_models/pixal3d_bf16.safetensors",)
    assert "Ruicheng/moge-2-vitl" in repos
    assert model.vram_mb and model.download_mb


def test_a_1536_grid_of_pixal_is_planned_with_what_it_was_measured_to_take(worker, tmp_path):
    models = {m.id: m for m in Engine(worker, tmp_path).manifest().models}
    model = models[pixal.PIXAL_ID]
    (grid,) = model.needs
    assert (grid.param, grid.at_least) == ("resolution", 1536)
    # Measured: 24,412 MiB at 1536 on three pictures, against at most 15,580 MiB at 1024.
    assert grid.memory.vram_mb >= 24412 > model.memory.vram_mb >= 15580
    assert grid.memory.ram_mb == model.memory.ram_mb
    # Pixal3D has no reduced mode: a 1536 grid is refused at once where it cannot fit.
    assert grid.reduced_memory is None and model.reduced_memory is None


def test_a_1536_grid_of_trellis_is_planned_above_the_reduced_figure(worker, tmp_path):
    models = {m.id: m for m in Engine(worker, tmp_path).manifest().models}
    trellis = models[MODEL_ID]
    (grid,) = trellis.needs
    assert (grid.param, grid.at_least) == ("resolution", 1536)
    assert grid.memory == trellis.memory
    # Measured: 9364 MiB under a cap, against 5314 MiB for 512 and 1024. Both reduced figures
    # must be there, or the SDK sends no reduced need and the job needs the full 15500 MiB.
    assert grid.reduced_memory == MemoryNeed(vram_mb=9400, ram_mb=trellis.reduced_memory.ram_mb)
    assert grid.reduced_memory.vram_mb >= 9364 > trellis.reduced_memory.vram_mb
    # The INT8 version always works at 1024 grids.
    assert models[INT8_ID].needs == []
