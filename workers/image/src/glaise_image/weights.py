"""Which files of the model this worker reads.

Only the files of the diffusers layout are wanted. The repository also holds a 7.75 GB single-file
copy of the transformer at its root, which this worker never reads. Finding the files on disk and
downloading the missing ones is the SDK's job (`glaise_worker.weights`).
"""

from __future__ import annotations

from pathlib import Path

from glaise_worker import Job, weights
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
