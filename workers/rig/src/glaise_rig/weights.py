"""Which files of the model this worker reads.

SkinTokens is two checkpoints (the model that writes a skeleton and its weights as tokens, and
the autoencoder that reads the weights back) and the description of a small language model
whose architecture it reuses: its configuration and tokenizer, not its weights. Finding the
files on disk and downloading the missing ones is the SDK's job (`glaise_worker.weights`).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from glaise_worker import Job, weights
from glaise_worker.weights import Repo

RIG_CHECKPOINT = "experiments/articulation_xl_quantization_256_token_4/grpo_1400.ckpt"
SKIN_CHECKPOINT = "experiments/skin_vae_2_10_32768/last.ckpt"

# The revisions are pinned: the checkpoints are read with Python's pickle (they hold their own
# configuration as objects), which runs what the file says. A file replaced upstream must not
# reach a machine unseen.
SKINTOKENS = Repo(
    "VAST-AI/SkinTokens",
    files=(RIG_CHECKPOINT, SKIN_CHECKPOINT),
    revision="79736cad0fd84de384d5eede659b4ebd24effe33",
)
# Everything but the weights: SkinTokens builds the architecture and loads its own.
LANGUAGE_MODEL = Repo(
    "Qwen/Qwen3-0.6B",
    files=(
        "config.json",
        "generation_config.json",
        "merges.txt",
        "tokenizer.json",
        "tokenizer_config.json",
        "vocab.json",
    ),
    revision="c1899de289a04d12100db370d81485cdf75e47ca",
)


@dataclass(frozen=True)
class Weights:
    """Where the files are: the folder that holds `experiments/`, and the language model's."""

    skintokens: Path
    language_model: Path


def ensure_weights(job: Job) -> Weights:
    """The files of the model, downloading what is missing first."""
    skintokens, language_model = weights.ensure(job, [SKINTOKENS, LANGUAGE_MODEL])
    return Weights(skintokens, language_model)
