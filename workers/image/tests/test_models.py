"""The models on offer, which tasks list them, and that each one is opened by its own loader."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from conftest import FakeBackend, FakePipeline

from glaise_image import flux2, flux3, qwen, weights
from glaise_image.params import GenerateParams
from glaise_image.worker import SAMPLING, ImageWorker
from glaise_worker import Job, Model, ModelMissing
from glaise_worker.engine import ApiError, Engine
from glaise_worker.params import parse

ALL = (*flux2.MODELS, *flux3.MODELS, *qwen.MODELS)


class RoutingBackend(FakeBackend):
    """Records which opener ran for which model, and what it was given."""

    def __init__(self) -> None:
        super().__init__()
        self.opened_with: list[tuple[str, tuple]] = []

    def open_nf4(self, path: Path, vram_budget_mb: int | None) -> FakePipeline:
        self.opened_with.append(("nf4", (path, vram_budget_mb)))
        return self.pipeline

    def open_flux2_variant(
        self, path: Path, checkpoint: Path, encoder: Path | None
    ) -> FakePipeline:
        self.opened_with.append(("flux2-file", (path, checkpoint, encoder)))
        return self.pipeline

    def open_flux3(self, path: Path, pup: Path, checkpoint: Path | None) -> FakePipeline:
        self.opened_with.append(("flux3", (path, pup, checkpoint)))
        return self.pipeline

    def open_flux3_int8(self, path: Path, comfy: Path, pup: Path | None) -> FakePipeline:
        self.opened_with.append(("flux3-int8", (path, comfy, pup)))
        return self.pipeline

    def open_qwen(self, path: Path) -> FakePipeline:
        self.opened_with.append(("qwen", (path,)))
        return self.pipeline


@pytest.fixture
def routed(tmp_path, monkeypatch) -> tuple[ImageWorker, RoutingBackend]:
    # One folder per repository of the model, as the SDK's `weights.ensure` returns them.
    monkeypatch.setattr(
        weights,
        "ensure_model_weights",
        lambda job, model: [tmp_path / f"repo{i}" for i, _ in enumerate(model.repos)],
    )
    backend = RoutingBackend()
    return ImageWorker(backend=backend, find_weights=lambda job: tmp_path / "base"), backend


def job_for(tmp_path: Path, model: Model) -> Job:
    output = tmp_path / "out"
    output.mkdir(exist_ok=True)
    return Job("j", tmp_path, output, threading.Event(), lambda _p: None, model)


def by_id(model_id: str) -> Model:
    return next(m for m in ALL if m.id == model_id)


def test_the_default_model_is_still_flux2_klein_4b_and_ids_are_unique():
    models = ImageWorker().models
    assert models[0].id == "flux-2-klein-4b"
    assert len({m.id for m in models}) == len(models)
    assert {m.role for m in models} == {"image"}


def test_variants_point_to_their_base_and_carry_files_to_fetch():
    bases = {flux2.BASE.id, flux3.BASE.id, qwen.BASE.id}
    for model in ALL:
        assert model.licence.name and model.download_mb is not None
        if model.variant_of is None:
            assert model.id in bases
        else:
            assert model.variant_of in bases and model.variant
            assert model.id.startswith(model.variant_of)
        if model.id != flux2.NF4.id:  # the NF4 version is computed from the base weights
            assert model.repos


def test_only_flux2_klein_4b_and_its_nf4_version_read_exactly_the_same_files():
    # Deleting the files of one of them deletes them for the other: the guide says so.
    twins = {
        tuple(sorted((a.id, b.id))) for a in ALL for b in ALL if a is not b and a.repos == b.repos
    }
    assert twins == {(flux2.BASE.id, flux2.NF4.id)}


def test_licences_are_declared_honestly():
    assert flux2.BASE.licence.commercial_use == "allowed"
    assert flux3.BASE.licence.commercial_use == "conditional"
    assert qwen.BASE.licence.commercial_use == "forbidden"
    assert {m.licence for m in qwen.MODELS} == {qwen.BASE.licence}  # versions keep their base's


def test_every_model_has_its_steps_and_guidance():
    assert SAMPLING[flux2.BASE.id] == (4, {"guidance_scale": 1.0})
    assert SAMPLING[flux3.BASE.id] == (16, {})
    assert SAMPLING[qwen.BASE.id] == (8, {"true_cfg_scale": 1.0})
    assert SAMPLING[flux3.INT8.id] == (8, {})  # half of the base model's 16, as in ComfyUI


def test_qwen_only_generates_while_the_flux_models_do_every_task():
    tasks = {spec.name: spec.model_ids for spec in ImageWorker().tasks()}
    assert set(tasks) == {
        "image.generate",
        "image.edit",
        "image.character",
        "image.view",
        "image.piece",
        "image.head",
        "image.topology",
    }
    assert tasks["image.generate"][0] == "flux-2-klein-4b"
    assert {m.id for m in qwen.MODELS} <= set(tasks["image.generate"])
    for name, ids in tasks.items():
        assert set(ids) >= {m.id for m in (*flux2.MODELS, *flux3.MODELS)}, name
        if name != "image.generate":
            assert not set(ids) & {m.id for m in qwen.MODELS}, name


def test_the_manifest_is_valid_and_the_engine_refuses_a_model_a_task_does_not_list(tmp_path):
    engine = Engine(ImageWorker(backend=FakeBackend()), tmp_path)
    request = {"job_id": "a", "task": "image.edit", "output_dir": "out", "params": {}}
    with pytest.raises(ApiError, match=r"unknown model 'qwen-image-2.1-turbo'"):
        engine.run({**request, "model": "qwen-image-2.1-turbo"})
    with pytest.raises(ApiError, match=r"unknown model 'flux-2-klein-4b-nf5'"):
        engine.run({**request, "model": "flux-2-klein-4b-nf5"})


@pytest.mark.parametrize(
    ("model_id", "opener"),
    [
        ("flux-2-klein-4b-nf4", "nf4"),
        ("flux-2-klein-4b-q8_0", "flux2-file"),
        ("flux-3-klein", "flux3"),
        ("flux-3-klein-fp8r", "flux3"),
        ("qwen-image-2.1-turbo", "qwen"),
        ("flux-3-klein-nvfp4", "flux3"),
        ("flux-3-klein-int8", "flux3-int8"),
        ("flux-3-klein-int8-pup", "flux3-int8"),
    ],
)
def test_each_model_is_opened_by_its_own_loader(routed, tmp_path, model_id, opener):
    worker, backend = routed
    model = by_id(model_id)
    worker.load(model, job_for(tmp_path, model))
    assert [name for name, _ in backend.opened_with] == [opener]
    assert backend.opened == []  # the plain FLUX.2 loader was not used


def test_the_base_flux2_model_uses_the_plain_loader(routed, tmp_path):
    worker, backend = routed
    worker.load(flux2.BASE, job_for(tmp_path, flux2.BASE))
    assert backend.opened == [tmp_path / "base"]
    assert backend.opened_with == []


def test_a_file_version_gets_the_checkpoint_of_its_own_repository(routed, tmp_path):
    worker, backend = routed
    model = by_id("flux-2-klein-4b-q4_k_m")
    worker.load(model, job_for(tmp_path, model))
    _, (path, checkpoint, encoder) = backend.opened_with[0]
    assert path == tmp_path / "repo0"
    assert checkpoint == tmp_path / "repo1" / "flux-2-klein-4b-Q4_K_M.gguf"
    assert encoder is None  # the original BF16 encoder, from the first repository


def test_an_fp8_version_gets_its_encoder_and_none_of_the_original_weights(routed, tmp_path):
    worker, backend = routed
    model = by_id("flux-2-klein-4b-q8_0-fp8")
    worker.load(model, job_for(tmp_path, model))
    _, (path, checkpoint, encoder) = backend.opened_with[0]
    assert (path, checkpoint.name) == (tmp_path / "repo0", "flux-2-klein-4b-Q8_0.gguf")
    assert encoder == tmp_path / "repo2" / "FLUX.2-klein-4B-text_encoder-FP8.safetensors"
    config, _, fp8_repo = model.repos
    assert not config.wants("text_encoder/model-00001-of-00002.safetensors")
    assert not config.wants("transformer/diffusion_pytorch_model.safetensors")
    assert config.wants("text_encoder/config.json") and config.wants("vae/config.json")
    assert fp8_repo.revision  # the loader knows this file's layout only
    assert model.licence == flux2.BASE.licence  # Apache-2.0, as unsloth's repository says


def test_flux3_checkpoints_come_from_the_variant_folder(routed, tmp_path):
    worker, backend = routed
    for model_id, expected in [
        ("flux-3-klein", None),
        ("flux-3-klein-nvfp4", tmp_path / "repo0" / "variants/nvfp4/model.safetensors"),
    ]:
        model = by_id(model_id)
        worker.load(model, job_for(tmp_path, model))
        _, (_, _, checkpoint) = backend.opened_with[-1]
        assert checkpoint == expected, model_id
        worker.unload()


def test_the_int8_version_reads_the_comfy_files_and_skips_the_bf16_weights(routed, tmp_path):
    worker, backend = routed
    model = flux3.INT8
    worker.load(model, job_for(tmp_path, model))
    assert backend.opened_with == [("flux3-int8", (tmp_path / "repo0", tmp_path / "repo1", None))]
    config, comfy = model.repos
    assert config.folders == ("vae/",)
    assert not [f for f in config.files if f.endswith(".safetensors")]
    assert all("int8" in f and "convrot" in f for f in comfy.files)
    assert flux3.PUP not in model.repos  # no prompt upsampler


def test_the_upsampled_int8_version_reads_the_int8_upsampler_and_no_bf16_weights(routed, tmp_path):
    worker, backend = routed
    model = by_id("flux-3-klein-int8-pup")
    worker.load(model, job_for(tmp_path, model))
    assert backend.opened_with == [
        ("flux3-int8", (tmp_path / "repo0", tmp_path / "repo1", tmp_path / "repo2"))
    ]
    config, comfy, pup = model.repos
    assert config == flux3.INT8_CONFIG
    assert all("int8" in f and "convrot" in f for f in comfy.files)
    assert flux3.UPSAMPLER_FILE in comfy.files
    assert pup.id == flux3.PUP.id and "model.safetensors" not in pup.files
    assert model.licence == flux3.INT8.licence  # the ComfyUI repository's FLUX Kommunity licence


def test_the_upsampled_int8_version_is_planned_for_an_8_gb_card_and_32_gb_of_ram():
    model = by_id("flux-3-klein-int8-pup")
    assert model.reduced_vram_mb is not None and model.reduced_ram_mb is not None
    assert model.reduced_vram_mb <= 8192 - 1024
    assert model.reduced_ram_mb <= 32768 - 4096
    assert model.reduced_vram_mb < model.vram_mb


def test_the_upsampled_int8_version_samples_as_the_original_does():
    assert SAMPLING.get("flux-3-klein-int8-pup") is None  # falls back on the base model's 16 steps
    assert by_id("flux-3-klein-int8-pup").variant_of == flux3.BASE.id


def test_the_int8_version_is_planned_for_an_8_gb_card_and_32_gb_of_ram():
    # The control plane's budget there: 8 GB less 1 GB of VRAM, 32 GB less 4 GB of RAM at most.
    model = flux3.INT8
    assert model.reduced_vram_mb is not None and model.reduced_ram_mb is not None
    assert model.reduced_vram_mb <= 8192 - 1024
    assert model.reduced_ram_mb <= 32768 - 4096
    assert model.parked_ram_mb < model.ram_mb


def test_the_fp8_version_is_planned_for_an_8_gb_card():
    # The control plane's budget there: 8 GB less 1 GB of VRAM, 32 GB less 4 GB of RAM at most.
    model = by_id("flux-2-klein-4b-q8_0-fp8")
    assert model.reduced_vram_mb is not None and model.reduced_ram_mb is not None
    assert model.reduced_vram_mb <= 8192 - 1024
    assert model.reduced_ram_mb <= 32768 - 4096


def test_a_second_model_is_opened_after_the_first_has_left(routed, tmp_path):
    worker, backend = routed
    worker.load(flux2.BASE, job_for(tmp_path, flux2.BASE))
    worker.unload()
    assert worker._pipe is None
    model = by_id("qwen-image-2.1-turbo")
    worker.load(model, job_for(tmp_path, model))
    assert [name for name, _ in backend.opened_with] == ["qwen"]
    assert backend.cache_emptied >= 1


@pytest.mark.parametrize("model_id", ["flux-2-klein-4b-nf4", "flux-2-klein-4b-q8_0"])
def test_a_flux2_version_is_placed_as_its_base_but_never_layer_by_layer(routed, tmp_path, model_id):
    # The fake pipeline holds 8000 MiB of weights: on the GPU from 13120 MiB usable.
    worker, backend = routed
    model = by_id(model_id)
    for free, expected in [(24000, "cuda"), (13119, "offload"), (2000, "offload")]:
        backend.free, backend.pipeline = free, FakePipeline()
        worker.load(model, job_for(tmp_path, model))
        assert backend.pipeline.moves == [expected], free
        worker.unload()


def test_each_flux2_version_declares_its_peak_on_the_gpu_and_taking_turns():
    # The worker puts a version on the GPU when it fits: the planner needs both figures.
    for model in flux2.MODELS[1:]:
        assert model.reduced_vram_mb is not None and model.reduced_ram_mb is not None, model.id
        assert model.reduced_vram_mb < model.vram_mb, model.id


def test_qwen_goes_to_the_gpu_when_it_fits(routed, tmp_path):
    worker, backend = routed
    backend.free = 80000
    worker.load(qwen.BASE, job_for(tmp_path, qwen.BASE))
    assert backend.pipeline.moves == ["cuda"]


def test_a_non_commercial_model_is_never_downloaded_by_a_task(monkeypatch, tmp_path):
    seen = {}

    def ensure(job, repos, download=True):
        seen["download"] = download
        raise ModelMissing("missing")

    monkeypatch.setattr(weights.weights, "ensure", ensure)
    with pytest.raises(ModelMissing, match="accept its licence first"):
        weights.ensure_model_weights(job_for(tmp_path, qwen.BASE), qwen.BASE)
    assert seen["download"] is False
    with pytest.raises(ModelMissing):
        weights.ensure_model_weights(job_for(tmp_path, flux3.BASE), flux3.BASE)
    assert seen["download"] is True


def test_the_sampling_of_the_chosen_model_reaches_the_pipeline(routed, tmp_path):
    worker, backend = routed
    model = qwen.BASE
    job = job_for(tmp_path, model)
    worker.load(model, job)
    result = worker.generate(parse(GenerateParams, {"prompt": "a teapot", "seed": 1}), job)
    call = backend.pipeline.calls[0]
    assert call["num_inference_steps"] == 8
    assert call["true_cfg_scale"] == 1.0
    assert "guidance_scale" not in call
    assert result.metadata["steps"] == 8


def test_flux2_keeps_four_steps_and_its_guidance(routed, tmp_path):
    worker, backend = routed
    job = job_for(tmp_path, flux2.NF4)
    worker.load(flux2.NF4, job)
    worker.generate(parse(GenerateParams, {"prompt": "a teapot", "seed": 1}), job)
    call = backend.pipeline.calls[0]
    assert (call["num_inference_steps"], call["guidance_scale"]) == (4, 1.0)
