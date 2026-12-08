"""What a worker author declares about a model: identity, licence and memory."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .archives import Archive
from .weights import Repo


@dataclass(frozen=True)
class Licence:
    """The licence of a model's weights, as its authors write it. Report it honestly."""

    name: str
    commercial_use: Literal["allowed", "conditional", "forbidden"]
    url: str | None = None


@dataclass(frozen=True)
class Need:
    """What a job needs when its parameter `param` is a number of at least `at_least`.

    Declare one when the model's own figures hold for some jobs only, for example when a larger
    grid needs more memory. The control plane plans each job with the largest figures among the
    entries its parameters reach; a reduced mode remains only when they all declare one.
    """

    param: str
    at_least: float
    vram_mb: int
    ram_mb: int
    reduced_vram_mb: int | None = None
    reduced_ram_mb: int | None = None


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
    # Jobs whose parameters need more than the figures above. Last, so that a model declared
    # with positional arguments keeps its meaning.
    needs: tuple[Need, ...] = ()
    # Files that come from an address of their own instead of the Hub (`archives.py`). A model
    # has repositories or archives, not both.
    archives: tuple[Archive, ...] = ()
