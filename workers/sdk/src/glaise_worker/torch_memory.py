"""GPU memory as PyTorch sees it, for workers whose model runs on PyTorch.

The SDK does not depend on PyTorch (ADR 0016) and must never be the one that imports it:
importing torch takes seconds and loads CUDA, which a status request or a manifest does not need.
These functions therefore look for a `torch` that the worker has already imported, and answer
zero until then.

What is counted is PyTorch's reserved memory in this process. It misses the CUDA context and
whatever another library allocates by itself; per-process figures from the driver are planned
(performance page of the documentation).
"""

from __future__ import annotations

import sys
from typing import Any

from .protocol import GpuReport

MIB = 1024 * 1024


def _torch() -> Any | None:
    """torch when something already imported it and a GPU is there, else None."""
    torch = sys.modules.get("torch")
    # While another thread is importing it, the module is there but still empty: a status
    # request that arrives during the loading of a model must answer zero, not fail.
    cuda = getattr(torch, "cuda", None)
    if cuda is None or not hasattr(cuda, "is_available") or not cuda.is_available():
        return None
    return torch


def gpu_report() -> GpuReport | None:
    """Whole-card memory from the driver, once the worker has imported torch."""
    try:
        torch = _torch()
        if torch is None:
            return None
        free, total = torch.cuda.mem_get_info()
        return GpuReport(
            name=torch.cuda.get_device_name(),
            vram_total_mb=int(total) // MIB,
            vram_free_mb=int(free) // MIB,
        )
    except (AttributeError, RuntimeError, OSError):
        # A concurrent CUDA initialisation or a driver failure must not break status.
        return None


def free_vram_mb() -> int:
    """What the driver says is free on the GPU, whoever uses the rest. 0 before torch is loaded."""
    torch = _torch()
    if torch is None:
        return 0
    free, _total = torch.cuda.mem_get_info()
    return int(free) // MIB


def empty_cache() -> None:
    """Give the memory PyTorch keeps for reuse back to the driver."""
    torch = _torch()
    if torch is not None:
        torch.cuda.empty_cache()


def cap_vram(budget_mb: int | None) -> None:
    """Make PyTorch refuse to reserve more than `budget_mb` in this process; None lifts the cap.

    The control plane plans with what each model declares. This is the guard behind the plan: a
    model that takes more than the budget fails with an out-of-memory error of its own instead of
    taking the memory of another program. It is also how a smaller card is imitated on a larger
    one, to measure what a model needs there. Like the other figures here it covers PyTorch's
    own memory only, and it does nothing before torch is imported.
    """
    torch = _torch()
    if torch is None:
        return
    _free, total = torch.cuda.mem_get_info()
    fraction = 1.0 if budget_mb is None else budget_mb * MIB / int(total)
    # PyTorch wants a share of the card between 0 and 1; a budget of zero still lets it start.
    torch.cuda.set_per_process_memory_fraction(min(1.0, max(fraction, 0.01)))


def reserved_mb() -> int:
    torch = _torch()
    return 0 if torch is None else int(torch.cuda.memory_reserved()) // MIB


def reset_peak() -> None:
    torch = _torch()
    if torch is not None:
        torch.cuda.reset_peak_memory_stats()


def peak_reserved_mb() -> int:
    torch = _torch()
    return 0 if torch is None else int(torch.cuda.max_memory_reserved()) // MIB
