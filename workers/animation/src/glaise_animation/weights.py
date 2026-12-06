"""Which files of the model this worker reads, and when it may fetch them.

UniMate is one checkpoint with its settings, and a text encoder (FLAN-T5 base) that reads the
sentence. The checkpoint is under a licence that forbids commercial use (CC BY-NC 4.0): it is
never downloaded unless the job says the user agreed (ADR 0021). Nothing is remembered of that
agreement: once the files are on disk, they are the answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from glaise_worker import Job, weights
from glaise_worker.weights import Repo

# The run of UniMate the prototype used, and its last checkpoint.
RUN = "unimate_uniml3d_f60_v3"
CHECKPOINT = f"{RUN}/checkpoints/checkpoint_step_150000.pt"

# The revisions are pinned: the checkpoint is read with Python's pickle, which runs what the
# file says. A file replaced upstream must not reach a machine unseen.
UNIMATE = Repo(
    "Linzhan/UniMate",
    files=(f"{RUN}/config.json", f"{RUN}/dataset_stats.npy", CHECKPOINT),
    revision="174fc755ec248d0c98f27759b7a95648e7f05905",
)
TEXT_ENCODER = Repo(
    "google/flan-t5-base",
    files=(
        "config.json",
        "model.safetensors",
        "special_tokens_map.json",
        "spiece.model",
        "tokenizer.json",
        "tokenizer_config.json",
    ),
    revision="7bcac572ce56db69c1ea7c8af255c5d7c9672fc2",
)


@dataclass(frozen=True)
class Weights:
    """Where the files are: the folder of the run (settings and checkpoint), the text encoder's."""

    run: Path
    text_encoder: Path


def ensure_weights(job: Job, download: bool) -> Weights:
    """The files of the model. Raises `ModelMissing` when they are absent and may not be fetched."""
    unimate, text_encoder = weights.ensure(job, [UNIMATE, TEXT_ENCODER], download=download)
    return Weights(unimate / RUN, text_encoder)
