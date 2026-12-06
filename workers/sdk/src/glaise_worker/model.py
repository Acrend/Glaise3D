"""What a worker author declares about a model: identity, licence and memory."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .weights import Repo


@dataclass(frozen=True)
class Licence:
    """The licence of a model's weights, as its authors write it. Report it honestly."""

    name: str
    commercial_use: Literal["allowed", "conditional", "forbidden"]
    url: str | None = None


@dataclass(frozen=True)
class Model:
    """A model the worker can bring to the GPU, with what it costs (in mebibytes)."""

    id: str
    title: str
    licence: Licence
    vram_mb: int  # measured peak while the model is on the GPU and working
    ram_mb: int  # measured peak of the process in the same conditions
    parked_ram_mb: int  # RAM the model occupies once parked
    reduced_vram_mb: int | None = None  # peak when parts of the model take turns on the GPU
    reduced_ram_mb: int | None = None
    download_mb: int | None = None
    repos: tuple[Repo, ...] = ()  # the selection used by the loader
    role: str | None = None
    variant_of: str | None = None
    variant: str | None = None
    summary: str | None = None
