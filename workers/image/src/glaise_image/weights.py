"""Find the files of the image models and load single-file transformers.

Only the files of the diffusers layout are wanted. The repository also holds a 7.75 GB single-file
copy of the transformer at its root, which this worker never reads. Finding the files on disk and
downloading the missing ones is the SDK's job (`glaise_worker.weights`).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from glaise_worker import Job, Model, ModelMissing, weights
from glaise_worker.weights import Repo

REPO = Repo(
    "black-forest-labs/FLUX.2-klein-4B",
    folders=("scheduler/", "text_encoder/", "tokenizer/", "transformer/", "vae/"),
    files=("model_index.json",),
)


def ensure_weights(job: Job) -> Path:
    """The folder of the complete model, downloading what is missing first."""
    [folder] = weights.ensure(job, [REPO])
    return folder


def ensure_model_weights(job: Job, model: Model) -> list[Path]:
    # The Models window asks for consent before explicitly fetching a non-commercial model.
    # A task or standalone load must never start that download itself.
    try:
        return weights.ensure(
            job, model.repos, download=model.licence.commercial_use != "forbidden"
        )
    except ModelMissing as error:
        raise ModelMissing(
            f"Download {model.title} from Models and accept its licence first."
        ) from error


def without_transformer_weights(repo: Repo) -> Repo:
    return replace(
        repo,
        folders=tuple(folder for folder in repo.folders if folder != "transformer/"),
        files=(*repo.files, "transformer/config.json"),
    )


def gguf_repo(repo_id: str, stem: str, variant: str) -> Repo:
    return Repo(repo_id, files=(f"{stem}-{variant}.gguf",))


def open_transformer(model_class: Any, path: Path, checkpoint: Path) -> Any:
    import torch
    from diffusers import BFLQuantizationConfig, GGUFQuantizationConfig

    config = GGUFQuantizationConfig if checkpoint.suffix == ".gguf" else BFLQuantizationConfig
    return model_class.from_single_file(
        str(checkpoint),
        config=str(path),
        subfolder="transformer",
        quantization_config=config(compute_dtype=torch.bfloat16),
        dtype=torch.bfloat16,
        local_files_only=True,
    )
