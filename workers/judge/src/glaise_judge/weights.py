"""The settings and weight loader shared by the judge models.

A vision model for llama.cpp is two files: the language model, and the projector that turns a
picture into something the language model reads (`mmproj`). The repository holds the model at
many levels of compression; only one is wanted. Finding the files on disk and downloading the
missing ones is the SDK's job (`glaise_worker.weights`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from glaise_worker import Job, Model, weights

from .llama import CONTEXT_TOKENS


@dataclass(frozen=True)
class JudgeModel:
    model: Model
    no_think: bool
    context_tokens: int = CONTEXT_TOKENS

    def ensure_weights(self, job: Job) -> tuple[Path, Path]:
        """Resolve the model and its projector, fetching missing files through the SDK."""
        [repo] = self.model.repos
        model_file, projector_file = repo.files
        [folder] = weights.ensure(job, self.model.repos)
        return folder / model_file, folder / projector_file
