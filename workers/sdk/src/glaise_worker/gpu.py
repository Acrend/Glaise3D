"""Whole-card memory before torch is loaded, or when work runs in a child process."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time

from . import torch_memory
from .protocol import GpuReport

_CACHE_SECONDS = 2.0
_lock = threading.Lock()
_observed_at = float("-inf")
_observed: GpuReport | None = None


def report(fresh: bool = False) -> GpuReport | None:
    """The card as seen now. `fresh` skips the short cache: use it to measure across an action."""
    return torch_memory.gpu_report() or _driver_report(fresh)


def _driver_report(fresh: bool = False) -> GpuReport | None:
    global _observed_at, _observed
    with _lock:
        if fresh or time.monotonic() - _observed_at >= _CACHE_SECONDS:
            _observed = _read_driver()
            _observed_at = time.monotonic()
        return _observed


def _read_driver() -> GpuReport | None:
    binary = shutil.which("nvidia-smi")
    if binary is None:
        return None
    try:
        result = subprocess.run(
            [binary, "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
            check=True,
            capture_output=True,
            text=True,
            timeout=1.0,
        )
        # The control plane targets one card. The default device is the first reported card.
        first = result.stdout.splitlines()[0]
        name, total, free = (field.strip() for field in first.rsplit(",", 2))
        return GpuReport(
            name=name, vram_total_mb=max(0, int(total)), vram_free_mb=max(0, int(free))
        )
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return None
