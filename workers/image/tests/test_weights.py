"""Which files of FLUX.2 klein this worker wants. The download itself is tested in the SDK."""

from __future__ import annotations

from glaise_image import weights
from glaise_worker.weights import RepoFile, select_files

REPOSITORY = [
    RepoFile("model_index.json", 10),
    RepoFile("README.md", 5),
    RepoFile("flux-2-klein-4b.safetensors", 7_750_000_000),  # the single-file copy: not wanted
    RepoFile("scheduler/scheduler_config.json", 20),
    RepoFile("text_encoder/model-00001-of-00002.safetensors", 400),
    RepoFile("tokenizer/tokenizer.json", 30),
    RepoFile("transformer/diffusion_pytorch_model.safetensors", 600),
    RepoFile("vae/config.json", 40),
    RepoFile("assets/teapot.png", 99),
]


def test_only_the_diffusers_layout_is_wanted():
    names = [f.name for f in select_files(weights.REPO, REPOSITORY)]
    assert names == [
        "model_index.json",
        "scheduler/scheduler_config.json",
        "text_encoder/model-00001-of-00002.safetensors",
        "tokenizer/tokenizer.json",
        "transformer/diffusion_pytorch_model.safetensors",
        "vae/config.json",
    ]


def test_the_repository_is_not_pinned():
    assert weights.REPO.id == "black-forest-labs/FLUX.2-klein-4B"
    assert weights.REPO.revision is None
