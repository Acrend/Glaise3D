"""The shape worker with a fake backend: manifest, life cycle, tasks, progress, cancellation."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import make_job
from PIL import Image

import glaise_shape.worker as worker_module
from glaise_shape import mvadapter, nvdiff, rasterise, ultratex
from glaise_shape.backend import Latent
from glaise_shape.export import PRESETS, Exported
from glaise_shape.repaint_job import MV_ADAPTER, Options, Projected, Repainted
from glaise_shape.worker import (
    FACES,
    HEAD,
    INT8,
    MODEL_ID,
    ExportParams,
    GenerateParams,
    HeadCutParams,
    HeadProjectParams,
    ProjectParams,
    RepaintParams,
    SamplingProgress,
    geometry_sampling,
)
from glaise_worker import Cancelled, InvalidParams, ModelMissing
from glaise_worker.params import json_schema, parse


@pytest.fixture(autouse=True)
def fake_export(monkeypatch):
    """`export_glb` needs a GPU: it is replaced where `worker.py` imported it."""
    calls = []

    def export_glb(mesh, grid_size, preset, report, cut_out=None):
        calls.append({"mesh": mesh, "grid_size": grid_size, "preset": preset, "cut_out": cut_out})
        report("meshing", "Rebuilding the surface", 0.0)
        report("writing", "Writing the file", 1.0)
        return Exported(
            glb=b"glb", views=b"png", facts={"face_count": 1, "requested_face_count": preset.faces}
        )

    monkeypatch.setattr(worker_module, "export_glb", export_glb)
    return calls


def write_picture(tmp_path, name="jobs/in/photo.png", mode="RGB", transparent=False):
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    colour = (200, 30, 30, 255) if mode == "RGBA" else (200, 30, 30)
    image = Image.new(mode, (64, 48), colour)
    if transparent:
        for x in range(32):
            for y in range(48):
                image.putpixel((x, y), (0, 0, 0, 0))
    image.save(path)
    return name


def generate(worker, tmp_path, cancel=None, **params):
    job, seen = make_job(tmp_path, cancel)
    values = parse(GenerateParams, {"image": write_picture(tmp_path), **params})
    worker.load(worker.models[0], job)
    return worker.generate(values, job), job, seen


# ─── Manifest ───────────────────────────────────────────────────────────────────────────────────


def test_both_tasks_offer_the_engines(worker):
    specs = {spec.name: spec for spec in worker.tasks()}
    assert set(specs) == {
        "shape.generate",
        "shape.export",
        "shape.repaint",
        "shape.project",
        "shape.head_cut",
        "shape.head_project",
        "shape.topology_prepare",
        "shape.topology_build",
    }
    engines = (MODEL_ID, "trellis-2-4b-int8", "pixal3d")
    for task in ("shape.generate", "shape.export"):
        assert specs[task].model == MODEL_ID and specs[task].model_ids == engines
    assert [model.id for model in worker.models] == [
        *engines,
        "birefnet",
        "rmbg-2.0",
        "ultratex",
        "mv-adapter",
        "glaise-head",
        "glaise-projection",
        "glaise-topology",
        "glaise",
        "nvdiffrast",
    ]


def test_the_repaint_manifest_offers_the_pinned_ultratex_model(worker):
    task = next(spec for spec in worker.tasks() if spec.name == "shape.repaint")
    assert task.title == "Paint a 3D model again from its picture"
    assert task.lane == "gpu" and not task.starts_creation
    assert task.model == "ultratex" and task.model_ids == ("ultratex", "mv-adapter")
    model = next(model for model in worker.models if model.id == task.model)
    assert model.role == "repaint" and model.licence.commercial_use == "forbidden"
    (repo,) = model.repos
    assert repo.id == "Comfy-Org/UltraTex"
    assert repo.revision == ultratex.REVISION == "42368baa82740df7888146a94989eb9f566651bd"
    assert repo.files == ultratex.FILES and len(set(repo.files)) == 6 and not repo.folders

    schema = task.schema()
    assert schema["required"] == ["source_model", "source_picture"]
    properties = schema["properties"]
    assert set(properties) == {
        "source_model",
        "source_picture",
        "materials",
        "reproject",
        "view_size",
        "seed",
        "model",
        "rasteriser",
    }
    assert properties["rasteriser"]["default"] == "glaise"
    assert properties["model"]["enum"] == ["ultratex", "mv-adapter"]
    assert properties["model"]["default"] == "ultratex"
    for source in schema["required"]:
        assert properties[source]["type"] == "string" and properties[source]["minLength"] == 1
    for option in ("materials", "reproject"):
        assert properties[option]["type"] == "boolean" and properties[option]["default"] is True
    seed = properties["seed"]
    assert seed["type"] == ["integer", "null"]
    assert (seed["minimum"], seed["maximum"]) == (0, 4294967295)
    defaults = parse(RepaintParams, {"source_model": "model.glb", "source_picture": "photo.png"})
    assert defaults.seed is None


def test_mv_adapter_manifest_lists_the_three_pinned_repositories(worker):
    model = next(model for model in worker.models if model.id == "mv-adapter")
    assert model.role == "repaint" and model.licence.commercial_use == "conditional"
    assert [(repo.id, repo.revision, repo.files) for repo in model.repos] == [
        (
            "stabilityai/stable-diffusion-xl-base-1.0",
            "462165984030d82259a11f4367a4eed129e94a7b",
            mvadapter.SDXL_FILES,
        ),
        (
            "madebyollin/sdxl-vae-fp16-fix",
            "207b116dae70ace3637169f1ddd2434b91b3a8cd",
            mvadapter.VAE_FILES,
        ),
        (
            "huanngzh/mv-adapter",
            "6de4033df6b53366f3c009d22f5ec434bb55e59f",
            (mvadapter.ADAPTER_FILE,),
        ),
    ]


@pytest.mark.parametrize(("asked", "used"), [(512, 512), (1024, 1024), (1536, 1024)])
def test_the_int8_version_works_at_512_or_1024(worker, backend, tmp_path, fake_export, asked, used):
    job, _ = make_job(tmp_path)
    job.model = INT8
    worker._backends[INT8.id] = (backend, lambda job: None)
    worker.load(INT8, job)
    values = parse(GenerateParams, {"image": write_picture(tmp_path), "resolution": asked})
    worker.generate(values, job)
    assert backend.generated[0]["resolution"] == used
    assert fake_export[0]["preset"].remesh_grid_limit == 384
    assert fake_export[0]["grid_size"] == used


def test_the_int8_version_fits_the_budget_measured_on_an_8_gb_laptop():
    # What the control plane detected on the RTX 5060 Laptop that measured it, desktop open and
    # WSL 2 given 28 GB: 5135 MiB of VRAM and 21290 MiB of RAM at the lowest.
    assert INT8.reduced_vram_mb is not None and INT8.reduced_ram_mb is not None
    assert INT8.reduced_vram_mb <= 5135
    assert INT8.reduced_ram_mb <= 21290


def test_the_generate_parameters_schema():
    schema = json_schema(GenerateParams)
    assert schema["required"] == ["image"]
    properties = schema["properties"]
    assert properties["resolution"]["enum"] == [512, 1024, 1536]
    assert properties["resolution"]["default"] == 1024
    assert properties["preset"]["enum"] == ["all_round", "game"]
    assert properties["preset"]["default"] == "all_round"
    assert properties["image"]["minLength"] == 1
    assert properties["seed"]["minimum"] == 0 and properties["seed"]["maximum"] == 4294967295


def test_the_export_parameters_schema():
    schema = json_schema(ExportParams)
    assert schema["required"] == ["latent"]
    assert schema["properties"]["preset"]["enum"] == ["all_round", "game"]


def test_every_preset_the_schema_offers_exists():
    assert set(json_schema(GenerateParams)["properties"]["preset"]["enum"]) == set(PRESETS)


@pytest.mark.parametrize("params, source", [(GenerateParams, "image"), (ExportParams, "latent")])
def test_export_options_are_typed_and_bounded(params, source):
    properties = json_schema(params)["properties"]
    assert properties["faces"]["type"] == ["integer", "null"]
    most = FACES["maximum"]
    assert (properties["faces"]["minimum"], properties["faces"]["maximum"]) == (2_000, most)
    for bad in (1_999, most + 1, 2_000.5, True):
        with pytest.raises(InvalidParams, match="`faces`"):
            parse(params, {source: "input", "faces": bad})
    for boundary in (2_000, most):
        assert parse(params, {source: "input", "faces": boundary}).faces == boundary
    for option in ("normal_map", "straighten"):
        assert properties[option] == {"type": "boolean", "default": True}
    assert properties["reproject"]["type"] == "boolean"
    assert properties["reproject"]["default"] is True
    assert "source picture" in properties["reproject"]["description"]
    for option in ("normal_map", "straighten", "reproject"):
        with pytest.raises(InvalidParams, match=option):
            parse(params, {source: "input", option: "false"})
        assert getattr(parse(params, {source: "input"}), option) is True
        assert getattr(parse(params, {source: "input", option: False}), option) is False


@pytest.mark.parametrize(
    "bad", [{"resolution": 768}, {"preset": "huge"}, {"seed": -1}, {"image": ""}]
)
def test_values_out_of_bounds_are_refused_before_the_job_starts(bad):
    with pytest.raises(InvalidParams):
        parse(GenerateParams, {"image": "a.png", **bad})


# ─── Life cycle ─────────────────────────────────────────────────────────────────────────────────


def test_the_weights_are_read_once_and_not_again_after_a_park(
    worker, backend, weight_reads, tmp_path
):
    job, _ = make_job(tmp_path)
    worker.load(worker.models[0], job)
    worker.park()
    worker.load(worker.models[0], job)
    assert len(weight_reads) == 1 and len(backend.opened) == 1
    assert backend.moves == ["gpu", "ram", "gpu"]


@pytest.mark.parametrize("parked", ["shape model", "painter"])
def test_a_park_gives_the_card_back_to_the_other_workers(worker, tmp_path, monkeypatch, parked):
    moves = []

    class FakePainter:
        def __init__(self, found):
            pass

        def open(self):
            pass

        def to(self, device):
            moves.append(device)

    monkeypatch.setattr(worker_module, "mvadapter_folders", lambda: None)
    monkeypatch.setattr(mvadapter, "Painter", FakePainter)
    monkeypatch.setattr(worker_module.torch_memory, "empty_cache", lambda: moves.append("empty"))
    model = worker.models[0] if parked == "shape model" else MV_ADAPTER
    worker.load(model, make_job(tmp_path)[0])
    worker.park()
    # Emptied once the model has left the card, not before.
    assert moves[-1] == "empty"
    if parked == "painter":
        assert moves[-2:] == ["cpu", "empty"]


def test_park_before_any_load_does_nothing(worker, backend):
    worker.park()
    assert backend.moves == []


def test_loading_mv_adapter_opens_the_painter_from_its_folders_and_moves_it_to_cuda(
    worker, tmp_path, monkeypatch
):
    folders = mvadapter.Folders(*(tmp_path / name for name in ("sdxl", "vae", "adapter")))
    calls = []

    def find_folders():
        calls.append("folders")
        return folders

    class FakePainter:
        def __init__(self, found):
            assert found == folders
            calls.append("create")

        def open(self):
            calls.append("open")

        def to(self, device):
            calls.append(device)

    monkeypatch.setattr(worker_module, "mvadapter_folders", find_folders)
    monkeypatch.setattr(mvadapter, "Painter", FakePainter)
    job, seen = make_job(tmp_path)
    worker.load(MV_ADAPTER, job)
    assert isinstance(worker._painter, FakePainter)
    assert calls == ["folders", "create", "open", "cuda"]
    assert [progress.fraction for progress in seen] == [0, 0.5, 1]


def test_unload_drops_the_pipeline_and_the_next_load_reads_the_disk_again(
    worker, backend, weight_reads, tmp_path
):
    worker.load(worker.models[0], make_job(tmp_path)[0])
    assert worker._pipe is not None
    worker.unload()
    assert worker._pipe is None and "ram" in backend.moves
    worker.unload()  # allowed when nothing is loaded
    worker.load(worker.models[0], make_job(tmp_path)[0])
    assert len(weight_reads) == 2 and len(backend.opened) == 2


def test_a_cancelled_load_keeps_nothing_half_loaded(worker, tmp_path):
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(Cancelled):
        worker.load(worker.models[0], make_job(tmp_path, cancel)[0])
    assert worker._pipe is None


# ─── shape.generate ─────────────────────────────────────────────────────────────────────────────


def test_a_path_outside_the_data_directory_is_refused_before_the_backend_is_used(
    worker, backend, tmp_path
):
    data = tmp_path / "data"
    data.mkdir()
    (tmp_path / "secret.png").write_bytes(b"x")
    job, _ = make_job(data)
    worker.load(worker.models[0], job)
    for bad in ["../secret.png", str(tmp_path / "secret.png")]:
        with pytest.raises(InvalidParams, match="`image`"):
            worker.generate(parse(GenerateParams, {"image": bad}), job)
    assert backend.cut_outs == [] and backend.generated == [] and backend.released == 0


def test_a_missing_picture_is_refused_before_the_backend_is_used(worker, backend, tmp_path):
    job, _ = make_job(tmp_path)
    worker.load(worker.models[0], job)
    with pytest.raises(InvalidParams, match="`image`"):
        worker.generate(parse(GenerateParams, {"image": "jobs/none.png"}), job)
    assert backend.cut_outs == [] and backend.generated == [] and backend.released == 0


def test_a_picture_that_is_not_one_is_refused(worker, backend, tmp_path):
    (tmp_path / "notes.png").write_text("text")
    job, _ = make_job(tmp_path)
    worker.load(worker.models[0], job)
    with pytest.raises(InvalidParams, match="`image`"):
        worker.generate(parse(GenerateParams, {"image": "notes.png"}), job)
    assert backend.generated == []


def test_the_subject_is_cut_out_of_a_picture_that_has_no_transparency(worker, backend, tmp_path):
    generate(worker, tmp_path)
    assert len(backend.cut_outs) == 1


def test_a_picture_that_is_already_cut_out_skips_the_cut_out(worker, backend, tmp_path):
    job, _ = make_job(tmp_path)
    worker.load(worker.models[0], job)
    name = write_picture(tmp_path, "cut.png", mode="RGBA", transparent=True)
    worker.generate(parse(GenerateParams, {"image": name}), job)
    assert backend.cut_outs == [] and len(backend.generated) == 1


def test_an_opaque_rgba_picture_is_still_cut_out(worker, backend, tmp_path):
    job, _ = make_job(tmp_path)
    worker.load(worker.models[0], job)
    name = write_picture(tmp_path, "opaque.png", mode="RGBA")
    worker.generate(parse(GenerateParams, {"image": name}), job)
    assert len(backend.cut_outs) == 1


def test_the_seed_given_is_the_one_used(worker, backend, tmp_path):
    result, _, _ = generate(worker, tmp_path, seed=7)
    assert result.metadata["seed"] == 7 and backend.generated[0]["seed"] == 7


def test_an_absent_seed_is_drawn_and_the_one_reported_is_the_one_used(worker, backend, tmp_path):
    results = [generate(worker, tmp_path)[0] for _ in range(4)]
    seeds = [r.metadata["seed"] for r in results]
    assert seeds == [g["seed"] for g in backend.generated]
    assert all(0 <= seed <= 4294967295 for seed in seeds) and len(set(seeds)) > 1


def test_the_task_runs_to_the_end_and_describes_its_files(worker, backend, tmp_path, fake_export):
    result, _job, seen = generate(worker, tmp_path, seed=5, resolution=512, preset="game")
    assert [(a.role, a.media_type) for a in result.artefacts] == [
        ("model", "model/gltf-binary"),
        ("views", "image/png"),
        ("latent", "application/octet-stream"),
        ("input", "image/png"),
        ("cut_out", "image/png"),
    ]
    paths = {a.role: tmp_path / a.path for a in result.artefacts}
    assert paths["model"].read_bytes() == b"glb"
    assert paths["views"].read_bytes() == b"png"
    assert Latent.load(paths["latent"]).grid_size == 512
    with Image.open(paths["input"]) as prepared:
        assert prepared.mode == "RGB" and prepared.width == prepared.height
    # The cut-out kept for the projection: the same square, with its transparency.
    assert paths["cut_out"] == paths["latent"].with_name("cut_out.png")
    with Image.open(paths["cut_out"]) as cut_out:
        assert cut_out.mode == "RGBA" and cut_out.size == (64, 64)
    assert fake_export[0]["cut_out"].mode == "RGBA"
    assert fake_export[0]["preset"].reproject
    assert all(a.bytes == (tmp_path / a.path).stat().st_size for a in result.artefacts)
    assert result.metadata == {
        "seed": 5,
        "resolution": 512,
        "preset": "game",
        "source_image": "jobs/in/photo.png",
        "requested_face_count": 60_000,
        "face_count": 1,
        "rasteriser": "glaise",
    }
    assert fake_export[0]["preset"] == PRESETS["game"] and fake_export[0]["grid_size"] == 512
    assert backend.generated[0]["resolution"] == 512
    fractions = [p.fraction for p in seen]
    assert fractions == sorted(fractions) and fractions[-1] == 1.0
    assert backend.released == 1


@pytest.mark.parametrize("params, source", [(GenerateParams, "image"), (ExportParams, "latent")])
def test_the_fine_settings_are_neutral_by_default_and_bounded(params, source):
    values = parse(params, {source: "input"})
    assert values.texture_size is None and values.smoothing == 0
    assert values.sharpness == 0.0 and values.crisp_metal is False
    assert json_schema(params)["properties"]["texture_size"]["enum"] == [1024, 2048, 4096, None]
    for bad in (
        {"texture_size": 3000},
        {"smoothing": -1},
        {"smoothing": 41},
        {"sharpness": 1.5},
        {"sharpness": -0.1},
        {"crisp_metal": "yes"},
    ):
        with pytest.raises(InvalidParams, match=next(iter(bad))):
            parse(params, {source: "input", **bad})
    fine = {"texture_size": 1024, "smoothing": 40, "sharpness": 1, "crisp_metal": True}
    values = parse(params, {source: "input", **fine})
    assert (values.texture_size, values.smoothing, values.sharpness) == (1024, 40, 1.0)


def test_the_geometry_sampling_is_a_setting_of_a_generation_only():
    for bad in ({"geometry_steps": 3}, {"geometry_steps": 51}, {"geometry_guidance": 0.5}):
        with pytest.raises(InvalidParams, match=next(iter(bad))):
            parse(GenerateParams, {"image": "input", **bad})
    with pytest.raises(InvalidParams, match="geometry_steps"):
        parse(ExportParams, {"latent": "input", "geometry_steps": 25})
    assert geometry_sampling(None, None) == {}
    assert geometry_sampling(25, None) == {"steps": 25}
    assert geometry_sampling(None, 5.0) == {"guidance_strength": 5.0}


def test_generate_passes_the_fine_settings_on(worker, backend, tmp_path, fake_export):
    generate(
        worker,
        tmp_path,
        texture_size=1024,
        smoothing=8,
        sharpness=0.5,
        crisp_metal=True,
        geometry_steps=25,
    )
    settings = fake_export[0]["preset"]
    assert (settings.texture_size, settings.smoothing) == (1024, 8)
    assert settings.sharpness == 0.5 and settings.crisp_metal is True
    assert backend.generated[0]["geometry"] == {"steps": 25}


@pytest.mark.parametrize("params, source", [(GenerateParams, "image"), (ExportParams, "latent")])
def test_the_cleaning_removes_hidden_walls_by_default_and_is_bounded(params, source):
    values = parse(params, {source: "input"})
    assert values.remove_hidden_walls is True and values.close_openings is False
    assert values.loose_pieces == 0.001
    for bad in (
        {"loose_pieces": -0.001},
        {"loose_pieces": 0.03},
        {"remove_hidden_walls": "no"},
        {"close_openings": 1},
    ):
        with pytest.raises(InvalidParams, match=next(iter(bad))):
            parse(params, {source: "input", **bad})
    values = parse(params, {source: "input", "loose_pieces": 0, "close_openings": True})
    assert values.loose_pieces == 0 and values.close_openings is True


def test_generate_passes_the_cleaning_settings_on(worker, tmp_path, fake_export):
    generate(worker, tmp_path)
    settings = fake_export[0]["preset"]
    assert settings.remove_hidden_walls is True and settings.close_openings is False
    assert settings.loose_pieces == 0.001

    generate(worker, tmp_path, remove_hidden_walls=False, loose_pieces=0.005, close_openings=True)
    settings = fake_export[1]["preset"]
    assert settings.remove_hidden_walls is False and settings.close_openings is True
    assert settings.loose_pieces == 0.005


# ─── The rasteriser ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("params, source", [(GenerateParams, "image"), (ExportParams, "latent")])
def test_both_rasterisers_are_offered_and_nvdiffrast_is_downloaded_like_a_model(
    params, source, worker
):
    field = json_schema(params)["properties"]["rasteriser"]
    assert field["enum"] == ["glaise", "nvdiffrast"] and field["default"] == "glaise"
    assert parse(params, {source: "input"}).rasteriser == "glaise"
    assert parse(params, {source: "input", "rasteriser": "nvdiffrast"}).rasteriser == "nvdiffrast"
    with pytest.raises(InvalidParams, match="rasteriser"):
        parse(params, {source: "input", "rasteriser": "opengl"})
    own, nvdiffrast = (model for model in worker.models if model.role == "rasteriser")
    assert own.id == "glaise" and own.licence.commercial_use == "allowed"
    assert not own.repos and not own.archives and own.download_mb is None
    # The test environment has no nvdiffrast compiled in: it is a download, with its licence.
    assert nvdiffrast.id == "nvdiffrast" and nvdiffrast.licence.commercial_use == "forbidden"
    assert nvdiffrast.archives == (nvdiff.WHEEL,) and not nvdiffrast.repos
    assert nvdiffrast.download_mb == 17


@pytest.mark.parametrize("task", ["generate", "export"])
def test_a_job_asking_for_nvdiffrast_before_its_download_fails_at_once(
    task, worker, tmp_path, backend, monkeypatch
):
    monkeypatch.setattr(rasterise.nvdiff, "installed", lambda: False)
    job, _ = make_job(tmp_path)
    if task == "generate":
        values = parse(
            GenerateParams, {"image": write_picture(tmp_path), "rasteriser": "nvdiffrast"}
        )
    else:
        latent = tmp_path / "jobs" / "earlier" / "latent.npz"
        latent.parent.mkdir(parents=True)
        latent.write_bytes(b"not read")
        values = parse(
            ExportParams, {"latent": "jobs/earlier/latent.npz", "rasteriser": "nvdiffrast"}
        )
    with pytest.raises(ModelMissing, match="Models window"):
        getattr(worker, task)(values, job)
    assert backend.generated == []


def test_an_export_draws_with_the_rasteriser_asked_for_and_says_so(worker, tmp_path, monkeypatch):
    drawn_with = []

    def export_glb(mesh, grid_size, preset, report, cut_out=None):
        drawn_with.append(rasterise.engine())
        return Exported(glb=b"glb", views=b"png", facts={"face_count": 1})

    monkeypatch.setattr(worker_module, "export_glb", export_glb)
    monkeypatch.setattr(rasterise.nvdiff, "installed", lambda: True)
    result, _, _ = generate(worker, tmp_path)
    assert result.metadata["rasteriser"] == "glaise"
    result, _, _ = generate(worker, tmp_path, rasteriser="nvdiffrast")
    assert drawn_with == ["glaise", "nvdiffrast"]
    assert result.metadata["rasteriser"] == "nvdiffrast"
    assert rasterise.engine() == "glaise"


def test_a_worker_built_with_nvdiffrast_offers_it_with_nothing_to_download(tmp_path):
    # Whether it is compiled in is decided when the worker is imported: a fresh interpreter, with
    # an empty package named nvdiffrast on its path, stands for an image built with it.
    (tmp_path / "nvdiffrast").mkdir()
    (tmp_path / "nvdiffrast" / "__init__.py").write_text("")
    script = (
        "import json\n"
        "from glaise_worker.params import json_schema\n"
        "from glaise_shape.worker import ExportParams, GenerateParams, RepaintParams, ShapeWorker\n"
        "print(json.dumps({\n"
        "    'enums': [json_schema(p)['properties']['rasteriser']['enum']\n"
        "              for p in (GenerateParams, ExportParams, RepaintParams)],\n"
        "    'models': {m.id: [m.licence.commercial_use, len(m.archives)]\n"
        "               for m in ShapeWorker.models if m.role == 'rasteriser'},\n"
        "}))\n"
    )
    path = os.pathsep.join([str(tmp_path), *sys.path])
    done = subprocess.run(
        [sys.executable, "-c", script],
        env={**os.environ, "PYTHONPATH": path},
        capture_output=True,
        text=True,
        check=True,
    )
    offered = json.loads(done.stdout)
    assert offered["enums"] == [["glaise", "nvdiffrast"]] * 3
    assert offered["models"] == {"glaise": ["allowed", 0], "nvdiffrast": ["forbidden", 0]}


def test_generate_applies_export_overrides_to_its_preset(worker, tmp_path, fake_export):
    result, _, _ = generate(
        worker, tmp_path, faces=3_000, preset="game", normal_map=False, straighten=False
    )
    settings = fake_export[0]["preset"]
    assert (settings.faces, settings.texture_size) == (3_000, 2_048)
    assert not settings.normal_map and not settings.straighten
    assert result.metadata["requested_face_count"] == 3_000
    assert result.metadata["face_count"] == 1


def test_a_cancellation_raised_while_sampling_propagates_and_the_backend_is_released(
    worker, backend, tmp_path
):
    cancel = threading.Event()
    original = backend.generate

    def cancel_during_sampling(pipe, picture, resolution, seed, on_step, geometry=None):
        def stop_after_the_first_loop(desc, done, total):
            on_step(desc, done, total)
            if desc == SamplingProgress.SHAPE and done == 1:
                cancel.set()

        return original(pipe, picture, resolution, seed, stop_after_the_first_loop)

    backend.generate = cancel_during_sampling
    job, _ = make_job(tmp_path, cancel)
    worker.load(worker.models[0], job)
    values = parse(GenerateParams, {"image": write_picture(tmp_path)})
    with pytest.raises(Cancelled):
        worker.generate(values, job)
    assert backend.released == 1
    assert not (job.output_dir / "model.glb").exists()
    assert not (job.output_dir / "latent.npz").exists()


def test_a_cancellation_during_the_export_releases_the_backend_too(
    worker, backend, tmp_path, monkeypatch
):
    def export_glb(mesh, grid_size, preset, report, cut_out=None):
        raise Cancelled

    monkeypatch.setattr(worker_module, "export_glb", export_glb)
    job, _ = make_job(tmp_path)
    worker.load(worker.models[0], job)
    with pytest.raises(Cancelled):
        worker.generate(parse(GenerateParams, {"image": write_picture(tmp_path)}), job)
    assert backend.released == 1


# ─── shape.export ───────────────────────────────────────────────────────────────────────────────


def saved_latent(tmp_path, grid_size=1024, cut_out=False):
    latent = Latent(
        shape=np.ones((4, 2), dtype=np.float32),
        texture=np.zeros((4, 3), dtype=np.float32),
        coords=np.zeros((4, 4), dtype=np.int32),
        grid_size=grid_size,
    )
    path = tmp_path / "jobs" / "old" / "latent.npz"
    path.parent.mkdir(parents=True)
    latent.save(path)
    if cut_out:
        Image.new("RGBA", (16, 16), (200, 30, 30, 255)).save(path.with_name("cut_out.png"))
    return "jobs/old/latent.npz"


def test_export_again_decodes_the_saved_latent_with_the_new_preset(
    worker, backend, tmp_path, fake_export
):
    name = saved_latent(tmp_path, grid_size=1536)
    job, seen = make_job(tmp_path)
    worker.load(worker.models[0], job)
    result = worker.export(parse(ExportParams, {"latent": name, "preset": "game"}), job)
    assert [(a.role, a.media_type) for a in result.artefacts] == [
        ("model", "model/gltf-binary"),
        ("views", "image/png"),
    ]
    assert (tmp_path / result.artefacts[0].path).read_bytes() == b"glb"
    assert result.metadata == {
        "resolution": 1536,
        "preset": "game",
        "source_latent": name,
        "requested_face_count": 60_000,
        "face_count": 1,
        "rasteriser": "glaise",
    }
    assert backend.decoded[0].grid_size == 1536
    assert fake_export[0]["preset"] == PRESETS["game"] and fake_export[0]["grid_size"] == 1536
    assert backend.released == 1
    fractions = [p.fraction for p in seen]
    assert fractions == sorted(fractions) and fractions[-1] == 1.0


@pytest.mark.parametrize("reproject", [True, False])
def test_an_export_hands_the_cut_out_on_for_a_step_after_it(
    worker, tmp_path, fake_export, reproject
):
    name = saved_latent(tmp_path, cut_out=True)
    job, _ = make_job(tmp_path)
    result = worker.export(parse(ExportParams, {"latent": name, "reproject": reproject}), job)
    handed = [a for a in result.artefacts if a.role == "cut_out"]
    assert [(a.media_type, a.path.endswith("/cut_out.png")) for a in handed] == [
        ("image/png", True)
    ]
    with Image.open(tmp_path / handed[0].path) as kept:
        assert (kept.mode, kept.getpixel((3, 3))) == ("RGBA", (200, 30, 30, 255))


def test_reexport_applies_overrides_to_the_new_preset(worker, tmp_path, fake_export):
    job, _ = make_job(tmp_path)
    values = parse(
        ExportParams,
        {
            "latent": saved_latent(tmp_path),
            "faces": 5_000,
            "normal_map": False,
            "straighten": False,
        },
    )
    result = worker.export(values, job)
    settings = fake_export[0]["preset"]
    assert (settings.faces, settings.texture_size) == (5_000, 4_096)
    assert not settings.normal_map and not settings.straighten
    assert result.metadata["requested_face_count"] == 5_000
    assert result.metadata["face_count"] == 1


def test_export_refuses_a_path_outside_and_a_missing_file(worker, backend, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    job, _ = make_job(data)
    (tmp_path / "x.npz").write_bytes(b"x")
    for bad in ["../x.npz", "jobs/none.npz"]:
        with pytest.raises(InvalidParams, match="`latent`"):
            worker.export(parse(ExportParams, {"latent": bad}), job)
    assert backend.decoded == [] and backend.released == 0


# The first bytes of a zip archive, which is what an `.npz` file is, and nothing behind them.
BROKEN_ARCHIVE = b"PK\x03\x04" + b"\0" * 40


@pytest.mark.parametrize(
    "content", ["text", "broken archive", "another archive", "empty", "wrong fields"]
)
def test_export_refuses_a_file_that_is_not_a_latent_by_its_name(worker, backend, tmp_path, content):
    path = tmp_path / "jobs" / "old" / "latent.npz"
    path.parent.mkdir(parents=True)
    if content == "text":
        path.write_text("not a latent")
    elif content == "broken archive":
        path.write_bytes(BROKEN_ARCHIVE)
    elif content == "another archive":
        np.savez(path, something=np.zeros(3))
    elif content == "wrong fields":
        fields = {name: np.zeros(3) for name in ("shape", "texture", "coords", "grid_size")}
        np.savez(path, **fields)
    else:
        path.write_bytes(b"")
    job, _ = make_job(tmp_path)
    with pytest.raises(InvalidParams, match=r"`latent`: latent\.npz is not a latent") as refused:
        worker.export(parse(ExportParams, {"latent": "jobs/old/latent.npz"}), job)
    # numpy answers a text file with the advice to load it without its guard: not passed on.
    assert "allow_pickle" not in str(refused.value)
    assert backend.decoded == []


@pytest.mark.parametrize(
    "passes",
    [(mvadapter.PAINT,), (ultratex.ALBEDO, ultratex.MATERIAL)],
    ids=["mv-adapter", "ultratex"],
)
def test_repaint_cuts_out_an_opaque_picture_writes_artefacts_and_reports_each_pass(
    worker, backend, tmp_path, monkeypatch, passes
):
    job, seen = make_job(tmp_path)
    (tmp_path / "source.glb").write_bytes(b"input mesh")
    source_picture = write_picture(tmp_path)
    painter = SimpleNamespace(device="cpu", sides=(768, 1024), passes=lambda materials: passes)
    worker._painter = painter
    monkeypatch.setattr(worker_module.secrets, "randbits", lambda bits: 42)

    def fake_repaint(source, cut_out, used_painter, options, report, on_step, simplify):
        assert source == b"input mesh" and cut_out.mode == "RGBA"
        assert used_painter is painter and options == Options(42, True, True, 768)
        report("preparing", "Finding the camera", 0.02)
        for which in used_painter.passes(options.materials):
            for step in range(which.steps + 1):
                on_step(which.name, step, which.steps)
        report("writing", "Writing the file", 0.94)
        return Repainted(b"output mesh", b"view board", b"painted views", {"coverage": 0.9})

    monkeypatch.setattr(worker_module, "repaint_glb", fake_repaint)
    params = parse(RepaintParams, {"source_model": "source.glb", "source_picture": source_picture})
    result = worker.repaint(params, job)
    assert [image.mode for image in backend.cut_outs] == ["RGB"]
    expected = [
        ("model", "model.glb", "model/gltf-binary", b"output mesh"),
        ("views", "views.png", "image/png", b"view board"),
        ("painted", "painted.png", "image/png", b"painted views"),
    ]
    *written, handed_on = result.artefacts
    assert_cut_out_handed_on(handed_on, job, tmp_path)
    for artefact, (role, filename, media_type, contents) in zip(written, expected, strict=True):
        assert (artefact.role, artefact.media_type, artefact.bytes) == (
            role,
            media_type,
            len(contents),
        )
        assert tmp_path / artefact.path == job.output_dir / filename
        assert (tmp_path / artefact.path).read_bytes() == contents
    assert result.metadata == {
        "seed": 42,
        "source_model": "source.glb",
        "source_picture": source_picture,
        "rasteriser": "glaise",
        "coverage": 0.9,
    }
    painting = [p for p in seen if p.stage == "painting"]
    labels = ["Painting the colours", "Painting the materials"]
    assert [(p.label, p.step, p.total) for p in painting] == [
        (labels[index], step, which.steps)
        for index, which in enumerate(passes)
        for step in range(which.steps + 1)
    ]
    assert painting[0].fraction == pytest.approx(0.10)
    assert painting[-1].fraction == pytest.approx(0.78)
    if len(passes) == 2:
        assert painting[4].fraction == painting[5].fraction == pytest.approx(0.44)
    fractions = [p.fraction for p in seen]
    assert fractions == sorted(fractions)


def assert_cut_out_handed_on(artefact, job, tmp_path):
    """The cut-out is beside the model of the job, where the step after it looks for it."""
    assert (artefact.role, artefact.media_type) == ("cut_out", "image/png")
    assert tmp_path / artefact.path == job.output_dir / "cut_out.png"
    with Image.open(tmp_path / artefact.path) as cut_out:
        assert cut_out.mode == "RGBA"


def test_a_repaint_draws_with_the_rasteriser_asked_for_and_says_so(worker, tmp_path, monkeypatch):
    drawn_with = []

    def fake_repaint(source, cut_out, painter, options, report, on_step, simplify):
        drawn_with.append(rasterise.engine())
        return Repainted(b"glb", b"board", b"painted", {})

    monkeypatch.setattr(worker_module, "repaint_glb", fake_repaint)
    monkeypatch.setattr(rasterise.nvdiff, "installed", lambda: True)
    worker._painter = SimpleNamespace(
        device="cpu", sides=mvadapter.SIDES, passes=lambda materials: (mvadapter.PAINT,)
    )
    (tmp_path / "source.glb").write_bytes(b"input mesh")
    picture = write_picture(tmp_path, mode="RGBA", transparent=True)
    asked = parse(RepaintParams, {"source_model": "source.glb", "source_picture": picture})
    results = [
        worker.repaint(replace(asked, rasteriser=name), make_job(tmp_path)[0])
        for name in ("glaise", "nvdiffrast")
    ]
    assert drawn_with == ["glaise", "nvdiffrast"]
    assert [result.metadata["rasteriser"] for result in results] == drawn_with
    assert rasterise.engine() == "glaise"


def test_a_repaint_paints_the_views_at_the_size_asked_for_if_its_painter_offers_it(
    worker, tmp_path, monkeypatch
):
    sides = []

    def fake_repaint(source, cut_out, painter, options, report, on_step, simplify):
        sides.append(options.view_side)
        return Repainted(b"glb", b"board", b"painted", {"view_size": options.view_side})

    monkeypatch.setattr(worker_module, "repaint_glb", fake_repaint)
    worker._painter = SimpleNamespace(
        device="cpu", sides=mvadapter.SIDES, passes=lambda materials: (mvadapter.PAINT,)
    )
    (tmp_path / "source.glb").write_bytes(b"input mesh")
    picture = write_picture(tmp_path, mode="RGBA", transparent=True)
    asked = {"source_model": "source.glb", "source_picture": picture}
    assert json_schema(RepaintParams)["properties"]["view_size"]["enum"] == [
        768,
        1024,
        1536,
        2048,
        None,
    ]
    for view_size in (None, 768, 1024):
        params = parse(RepaintParams, {**asked, "view_size": view_size})
        result = worker.repaint(params, make_job(tmp_path)[0])
        assert result.metadata["view_size"] == sides[-1]
    assert sides == [768, 768, 1024]
    # UltraTex paints at 1536, MV-Adapter does not: refused before anything is painted.
    with pytest.raises(InvalidParams, match="`view_size`: this painter paints views of 768, 1024"):
        worker.repaint(parse(RepaintParams, {**asked, "view_size": 1536}), make_job(tmp_path)[0])
    assert len(sides) == 3
    with pytest.raises(InvalidParams):
        parse(RepaintParams, {**asked, "view_size": 900})


def test_a_repaint_refuses_nvdiffrast_before_it_is_downloaded(worker, tmp_path, monkeypatch):
    monkeypatch.setattr(rasterise.nvdiff, "installed", lambda: False)
    monkeypatch.setattr(worker_module, "repaint_glb", lambda *args: pytest.fail("painted"))
    worker._painter = SimpleNamespace(
        device="cpu", sides=mvadapter.SIDES, passes=lambda materials: (mvadapter.PAINT,)
    )
    (tmp_path / "source.glb").write_bytes(b"input mesh")
    picture = write_picture(tmp_path, mode="RGBA", transparent=True)
    asked = parse(
        RepaintParams,
        {"source_model": "source.glb", "source_picture": picture, "rasteriser": "nvdiffrast"},
    )
    with pytest.raises(ModelMissing, match="Models window"):
        worker.repaint(asked, make_job(tmp_path)[0])


def test_repaint_reports_a_broken_glb_as_invalid_params(worker, backend, tmp_path):
    job, _ = make_job(tmp_path)
    (tmp_path / "broken.glb").write_bytes(b"broken")
    source_picture = write_picture(tmp_path, mode="RGBA", transparent=True)
    worker._painter = SimpleNamespace(
        device="cpu", sides=ultratex.SIDES, passes=lambda materials: (ultratex.ALBEDO,)
    )
    params = parse(RepaintParams, {"source_model": "broken.glb", "source_picture": source_picture})
    with pytest.raises(InvalidParams, match=r"`source_model`: The GLB"):
        worker.repaint(params, job)
    assert not list(job.output_dir.iterdir())
    assert not backend.cut_outs


def test_a_projection_writes_the_model_and_hands_the_cut_out_on(worker, tmp_path, monkeypatch):
    drawn_with = []

    def fake_project(source, cut_out, device, report, simplify):
        assert source == b"input mesh" and cut_out.mode == "RGBA"
        assert device == "cpu"
        drawn_with.append(rasterise.engine())
        report("preparing", "Finding where the picture was taken from", 0.05)
        report("writing", "Writing the file", 0.9)
        return Projected(b"output mesh", b"view board", {"picture_iou": 0.9})

    monkeypatch.setattr(worker_module, "project_glb", fake_project)
    monkeypatch.setattr(worker_module, "PROJECTION_DEVICE", "cpu")
    monkeypatch.setattr(rasterise.nvdiff, "installed", lambda: True)
    (tmp_path / "source.glb").write_bytes(b"input mesh")
    source_picture = write_picture(tmp_path, mode="RGBA", transparent=True)
    asked = parse(ProjectParams, {"source_model": "source.glb", "source_picture": source_picture})

    job, seen = make_job(tmp_path)
    result = worker.project(asked, job)
    model, views, handed_on = result.artefacts
    assert (model.role, model.media_type) == ("model", "model/gltf-binary")
    assert (tmp_path / model.path).read_bytes() == b"output mesh"
    assert (views.role, (tmp_path / views.path).read_bytes()) == ("views", b"view board")
    assert_cut_out_handed_on(handed_on, job, tmp_path)
    assert result.metadata == {
        "source_model": "source.glb",
        "source_picture": source_picture,
        "rasteriser": "glaise",
        "picture_iou": 0.9,
    }
    assert [p.stage for p in seen] == ["preparing", "preparing", "writing"]

    again = worker.project(replace(asked, rasteriser="nvdiffrast"), make_job(tmp_path)[0])
    assert drawn_with == ["glaise", "nvdiffrast"]
    assert again.metadata["rasteriser"] == "nvdiffrast" and rasterise.engine() == "glaise"


def test_a_projection_needs_no_weights_and_plans_its_memory(worker, tmp_path):
    task = next(spec for spec in worker.tasks() if spec.name == "shape.project")
    assert task.lane == "gpu" and not task.starts_creation
    assert task.model == "glaise-projection" and task.model_ids == ("glaise-projection",)
    projection = next(model for model in worker.models if model.id == task.model)
    assert projection.role == "projection" and projection.vram_mb > 0
    assert not projection.repos and projection.licence.commercial_use == "allowed"
    # Nothing to read from disk: loading it leaves the worker as it was.
    worker.load(projection, make_job(tmp_path)[0])
    assert worker._pipe is None and worker._painter is None


def test_a_projection_refuses_a_broken_glb_and_a_missing_rasteriser(worker, tmp_path, monkeypatch):
    (tmp_path / "broken.glb").write_bytes(b"broken")
    source_picture = write_picture(tmp_path, mode="RGBA", transparent=True)
    monkeypatch.setattr(worker_module, "PROJECTION_DEVICE", "cpu")
    asked = parse(ProjectParams, {"source_model": "broken.glb", "source_picture": source_picture})
    job, _ = make_job(tmp_path)
    with pytest.raises(InvalidParams, match=r"`source_model`: The GLB"):
        worker.project(asked, job)
    assert not list(job.output_dir.iterdir())

    monkeypatch.setattr(rasterise.nvdiff, "installed", lambda: False)
    with pytest.raises(ModelMissing, match="Models window"):
        worker.project(replace(asked, rasteriser="nvdiffrast"), make_job(tmp_path)[0])


# ─── Progress of the sampling loops ─────────────────────────────────────────────────────────────


def run_loops(resolution, steps=5):
    progress = SamplingProgress(resolution)
    names = [SamplingProgress.STRUCTURE]
    names += [SamplingProgress.SHAPE] * (1 if resolution == 512 else 2)
    names.append(SamplingProgress.TEXTURE)
    reports = []
    for desc in names:
        for done in range(steps + 1):
            reports.append(progress.step(desc, done, steps))
    return reports


@pytest.mark.parametrize(("resolution", "loops"), [(512, 3), (1024, 4), (1536, 4)])
def test_the_sampling_fraction_never_decreases_and_ends_at_one(resolution, loops):
    reports = run_loops(resolution)
    assert len(reports) == loops * 6
    fractions = [fraction for _, _, fraction in reports]
    assert fractions == sorted(fractions)
    assert fractions[0] == 0.0 and fractions[-1] == pytest.approx(1.0)


def test_the_stage_names_follow_the_loops():
    stages = [stage for stage, _, _ in run_loops(1024)]
    assert [s for i, s in enumerate(stages) if i == 0 or s != stages[i - 1]] == [
        "structure",
        "shape",
        "texture",
    ]
    labels = {label for _, label, _ in run_loops(1024)}
    assert labels == {"Sampling the structure", "Sampling the shape", "Sampling the textures"}


def test_the_second_shape_loop_continues_where_the_first_stopped():
    reports = run_loops(1024, steps=4)
    shape = [f for stage, _, f in reports if stage == "shape"]
    first, second = shape[:5], shape[5:]
    assert second[0] == pytest.approx(first[-1])
    assert second[-1] > first[-1]
    assert first[-1] - first[0] == pytest.approx(second[-1] - second[0])


def test_a_512_run_has_one_shape_loop_and_so_gives_it_more_of_the_bar():
    def shape_share(resolution):
        shape = [f for stage, _, f in run_loops(resolution) if stage == "shape"]
        return shape[-1] - shape[0]

    assert shape_share(512) == pytest.approx(3 / 7)
    assert shape_share(1024) == pytest.approx(6 / 10)


def test_an_unknown_loop_name_is_reported_without_failing():
    stage, label, fraction = SamplingProgress(512).step("Something new", 1, 4)
    assert (stage, label) == ("structure", "Sampling the structure") and 0 <= fraction <= 1


def test_export_again_projects_the_cut_out_kept_beside_the_latent(worker, tmp_path, fake_export):
    job, _ = make_job(tmp_path)
    worker.export(parse(ExportParams, {"latent": saved_latent(tmp_path, cut_out=True)}), job)
    cut_out = fake_export[0]["cut_out"]
    assert (cut_out.mode, cut_out.size) == ("RGBA", (16, 16))
    assert fake_export[0]["preset"].reproject


def test_export_again_without_a_kept_cut_out_goes_on_without_it(worker, tmp_path, fake_export):
    job, _ = make_job(tmp_path)
    worker.export(parse(ExportParams, {"latent": saved_latent(tmp_path)}), job)
    assert fake_export[0]["cut_out"] is None and fake_export[0]["preset"].reproject


def test_an_unreadable_cut_out_is_left_out(worker, tmp_path, fake_export):
    name = saved_latent(tmp_path)
    (tmp_path / "jobs" / "old" / "cut_out.png").write_text("not a picture")
    worker.export(parse(ExportParams, {"latent": name}), make_job(tmp_path)[0])
    assert fake_export[0]["cut_out"] is None


def test_a_cut_out_that_is_a_link_is_not_followed(worker, tmp_path, fake_export):
    name = saved_latent(tmp_path)
    elsewhere = tmp_path / "elsewhere.png"
    Image.new("RGBA", (8, 8)).save(elsewhere)
    (tmp_path / "jobs" / "old" / "cut_out.png").symlink_to(elsewhere)
    worker.export(parse(ExportParams, {"latent": name}), make_job(tmp_path)[0])
    assert fake_export[0]["cut_out"] is None


@pytest.mark.parametrize("task", ["generate", "export"])
def test_the_projection_can_be_turned_off(worker, tmp_path, fake_export, task):
    if task == "generate":
        generate(worker, tmp_path, reproject=False)
    else:
        values = {"latent": saved_latent(tmp_path, cut_out=True), "reproject": False}
        worker.export(parse(ExportParams, values), make_job(tmp_path)[0])
    assert not fake_export[0]["preset"].reproject


def test_the_facts_of_the_projection_reach_the_result(worker, tmp_path, monkeypatch):
    facts = {"accepted": True, "iou": 0.91, "azimuth_degrees": 12.5, "elevation_degrees": 4.0}

    def export_glb(mesh, grid_size, preset, report, cut_out=None):
        return Exported(glb=b"glb", views=b"png", facts={"reprojection": facts})

    monkeypatch.setattr(worker_module, "export_glb", export_glb)
    result, _, _ = generate(worker, tmp_path)
    assert result.metadata["reprojection"] == facts


# ─── The head of a character (ADR 0055) ─────────────────────────────────────────────────────────


def test_the_head_tasks_plan_their_memory_with_a_model_that_is_code(worker, tmp_path):
    specs = {spec.name: spec for spec in worker.tasks()}
    for name in ("shape.head_cut", "shape.head_project"):
        assert specs[name].model == HEAD.id and specs[name].model_ids == (HEAD.id,)
    assert HEAD.role == "head" and HEAD.vram_mb > 0 and not HEAD.repos
    assert HEAD.licence.commercial_use == "allowed"
    job, _ = make_job(tmp_path)
    worker.load(HEAD, job)  # nothing to read: no weights, no backend
    assert worker._pipe is None and worker._painter is None


def write_character(tmp_path):
    """The lathe character of `test_head.py` in a generation's folder, with its cut-out."""
    from test_head import PROFILE, lathe, refined, textured

    from glaise_shape import glb

    positions, triangles = lathe(refined(PROFILE))
    model = textured(positions, triangles)
    folder = tmp_path / "jobs" / "gen"
    folder.mkdir(parents=True, exist_ok=True)
    written = glb.Model(
        positions=model.positions,
        normals=model.normals,
        uvs=model.uvs,
        triangles=model.triangles,
        base_colour_png=_png(Image.new("RGB", (512, 512), (128, 128, 128))),
        metallic_roughness_png=_png(Image.new("RGB", (8, 8), (255, 128, 0))),
    )
    (folder / "model.glb").write_bytes(glb.encode(written))
    # The cut-out: the silhouette of a thin upright figure in the middle of the frame.
    cut_out = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    cut_out.paste((128, 128, 128, 255), (110, 20, 146, 236))
    cut_out.save(folder / worker_module.CUT_OUT_FILE)
    return "jobs/gen/model.glb", len(model.triangles)


def _png(image):
    import io

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_the_head_is_cut_drawn_redrawn_and_laid_back_on_the_cpu(worker, tmp_path, monkeypatch):
    from glaise_shape import glb, head

    monkeypatch.setattr(worker_module, "HEAD_DEVICE", "cpu")
    monkeypatch.setattr(worker_module, "simplified", None)
    source, face_count = write_character(tmp_path)

    job, seen = make_job(tmp_path)
    result = worker.head_cut(parse(HeadCutParams, {"source_model": source}), job)
    roles = [artefact.role for artefact in result.artefacts]
    assert roles == ["head", "head_render", "head_source", "head_cut"]
    bundle = head.Bundle.loads((tmp_path / result.artefacts[0].path).read_text())
    assert bundle.model == source and bundle.picture is None
    assert bundle.render == result.artefacts[1].path and bundle.cut == result.artefacts[3].path
    assert bundle.source == result.artefacts[2].path
    render = Image.open(tmp_path / bundle.render)
    assert render.mode == "RGBA" and render.size == (head.DRAW_SIZE, head.DRAW_SIZE)
    source_head = Image.open(tmp_path / bundle.source)
    assert source_head.size == render.size
    assert 0.79 <= result.metadata["neck_share"] <= 0.85
    assert result.metadata["face_count"] == face_count
    assert [p.stage for p in seen] == ["cutting", "drawing"]

    # What `image.head` does: a picture of the same size, and the bundle that names it.
    redrawn = tmp_path / "jobs" / "img" / "head_picture.png"
    redrawn.parent.mkdir(parents=True)
    Image.new("RGB", render.size, (230, 20, 20)).save(redrawn)
    bundle.picture = "jobs/img/head_picture.png"
    (redrawn.parent / "head.json").write_text(bundle.dumps())

    job, _ = make_job(tmp_path)
    projected = worker.head_project(parse(HeadProjectParams, {"head": "jobs/img/head.json"}), job)
    assert [artefact.role for artefact in projected.artefacts] == ["model", "views", "cut_out"]
    # A step after the head finds the picture where the cut found it: beside the model.
    assert_cut_out_handed_on(projected.artefacts[2], job, tmp_path)
    after = glb.decode((tmp_path / projected.artefacts[0].path).read_bytes())
    assert len(after.triangles) == face_count
    texture = after.base_colour[..., :3].astype(int)
    # The picture and its mirror reach the head: 0.338 of its texels take most of their colour
    # from them, and the texture holds 17 744 reddish texels, margins included (measured).
    assert projected.metadata["reprojection"]["coverage"] > 0.1
    assert ((texture[..., 0] - texture[..., 2]) > 40).sum() > 5000
    assert projected.metadata["source_model"] == source
    assert projected.metadata["head_picture"] == "jobs/img/head_picture.png"
    # Outside the image of the worker there is no YuNet: the head is laid as it was (ADR 0062).
    assert projected.metadata["eyes"] == {"smoothed": False, "skipped": "no_detector"}

    # With a detector that finds no face on the red picture, and with the smoothing turned off.
    monkeypatch.setattr(worker_module, "face_detector", lambda: lambda _: np.zeros((0, 15)))
    for params, reason in (
        ({"head": "jobs/img/head.json"}, "no_face"),
        ({"head": "jobs/img/head.json", "smooth_eyes": False}, "turned_off"),
    ):
        job, _ = make_job(tmp_path)
        projected = worker.head_project(parse(HeadProjectParams, params), job)
        assert projected.metadata["eyes"] == {"smoothed": False, "skipped": reason}


def test_a_head_that_could_not_be_projected_fails_with_its_own_error(worker, tmp_path, monkeypatch):
    from glaise_shape import glb, head, reproject
    from glaise_worker.errors import error_info

    class OutOfMemoryError(RuntimeError):  # PyTorch's, which the SDK knows by its name
        pass

    def full_card(*_, **__):
        raise OutOfMemoryError("CUDA out of memory")

    monkeypatch.setattr(worker_module, "HEAD_DEVICE", "cpu")
    monkeypatch.setattr(worker_module, "simplified", None)
    source, face_count = write_character(tmp_path)
    folder = tmp_path / "jobs" / "gen"
    model = glb.decode((folder / "model.glb").read_bytes())
    cut = head.cut(model.positions, model.triangles)
    (folder / "head_cut.npz").write_bytes(head.save_cut(cut, face_count))
    Image.new("RGBA", (64, 64), (128, 128, 128, 255)).save(folder / "head.png")
    Image.new("RGB", (64, 64), (230, 20, 20)).save(folder / "head_picture.png")
    bundle = head.Bundle(
        model=source,
        cut="jobs/gen/head_cut.npz",
        render="jobs/gen/head.png",
        camera=[0.0] * 6,  # never used: the projection fails before it draws
        neck_y=cut.neck_y,
        picture="jobs/gen/head_picture.png",
    )
    (folder / "head.json").write_text(bundle.dumps())
    monkeypatch.setattr(reproject, "_view", full_card)

    job, _ = make_job(tmp_path)
    # The projection is the whole job: a model written again as it was is not a result.
    with pytest.raises(OutOfMemoryError) as raised:
        worker.head_project(parse(HeadProjectParams, {"head": "jobs/gen/head.json"}), job)
    assert error_info(raised.value).code == "out_of_memory"
    assert not (job.output_dir / "model.glb").exists()


def test_a_model_without_its_cut_out_cannot_be_cut(worker, tmp_path):
    source, _ = write_character(tmp_path)
    (tmp_path / "jobs" / "gen" / worker_module.CUT_OUT_FILE).unlink()
    job, _ = make_job(tmp_path)
    with pytest.raises(InvalidParams, match=r"cut_out.png"):
        worker.head_cut(parse(HeadCutParams, {"source_model": source}), job)


def test_a_head_that_was_not_redrawn_is_refused(worker, tmp_path):
    from glaise_shape import head

    job, _ = make_job(tmp_path)
    bundle = head.Bundle("m.glb", "c.npz", "r.png", [0.0] * 6, 0.5)
    (tmp_path / "head.json").write_text(bundle.dumps())
    with pytest.raises(InvalidParams, match="not redrawn"):
        worker.head_project(parse(HeadProjectParams, {"head": "head.json"}), job)
    (tmp_path / "other.json").write_text('{"format": "other"}')
    with pytest.raises(InvalidParams, match="`head`"):
        worker.head_project(parse(HeadProjectParams, {"head": "other.json"}), job)


@pytest.mark.parametrize(
    ("file", "content", "named"),
    [
        ("cut", BROKEN_ARCHIVE, "`head`"),
        ("cut", b"", "`head`"),
        ("render", b"not a picture", r"`head\.render`: head\.png is not a picture"),
        ("picture", b"not a picture", r"`head\.picture`: head_picture\.png is not a picture"),
        ("picture", "cut short", r"`head\.picture`: head_picture\.png is not a picture"),
        ("render", "cut short", r"`head\.render`: head\.png is not a picture"),
    ],
    ids=[
        "broken cut",
        "empty cut",
        "render not a picture",
        "picture not a picture",
        "picture cut short",
        "render cut short",
    ],
)
def test_a_head_whose_cut_or_pictures_cannot_be_read_is_refused_by_its_name(
    worker, tmp_path, file, content, named
):
    from glaise_shape import glb, head

    source, face_count = write_character(tmp_path)
    folder = tmp_path / "jobs" / "gen"
    model = glb.decode((folder / "model.glb").read_bytes())
    cut = head.cut(model.positions, model.triangles)
    names = {"cut": "head_cut.npz", "render": "head.png", "picture": "head_picture.png"}
    files = {
        "cut": head.save_cut(cut, face_count),
        "render": _png(Image.new("RGBA", (128, 128), (128, 128, 128, 255))),
        "picture": _png(Image.new("RGB", (128, 128), (230, 20, 20))),
    }
    # A picture cut short still opens: it fails when its pixels are read.
    files[file] = files[file][: len(files[file]) // 2] if content == "cut short" else content
    for which, data in files.items():
        (folder / names[which]).write_bytes(data)
    bundle = head.Bundle(
        model=source,
        cut="jobs/gen/head_cut.npz",
        render="jobs/gen/head.png",
        camera=[0.0] * 6,
        neck_y=cut.neck_y,
        picture="jobs/gen/head_picture.png",
    )
    (folder / "head.json").write_text(bundle.dumps())
    job, _ = make_job(tmp_path)
    with pytest.raises(InvalidParams, match=named):
        worker.head_project(parse(HeadProjectParams, {"head": "jobs/gen/head.json"}), job)
    assert not (job.output_dir / "model.glb").exists()
