"""Which files of the model this worker reads.

A vision model for llama.cpp is two files: the language model, and the projector that turns a
picture into something the language model reads (`mmproj`). The repository holds the model at
many levels of compression; only one is wanted. Finding the files on disk and downloading the
missing ones is the SDK's job (`glaise_worker.weights`).
"""

from __future__ import annotations

from pathlib import Path

from glaise_worker import Job, weights
from glaise_worker.weights import Repo

MODEL_FILE = "Qwen3.5-9B-Q8_0.gguf"
PROJECTOR_FILE = "mmproj-F16.gguf"

# The revision is pinned: the marks of a review should not change because a file was replaced
# upstream. It is the one the prototype's judge ran on.
REPO = Repo(
    "unsloth/Qwen3.5-9B-GGUF",
    files=(MODEL_FILE, PROJECTOR_FILE),
    revision="3885219b6810b007914f3a7950a8d1b469d598a5",
)


def ensure_weights(job: Job) -> tuple[Path, Path]:
    """The model and its projector, downloading what is missing first."""
    [folder] = weights.ensure(job, [REPO])
    return folder / MODEL_FILE, folder / PROJECTOR_FILE
