"""Everything that touches PyTorch or diffusers, behind one small object.

`torch`, `diffusers` and `huggingface_hub` are imported inside the methods that use them, never at
the top of a module. Building the manifest, answering a status request and running the unit tests
then need none of them: importing torch takes seconds and loads CUDA. The worker receives a
backend, and the tests give it a fake one.
"""

from __future__ import annotations

import sys
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

MIB = 1024 * 1024


def _torch_if_loaded() -> Any | None:
    """torch when something already imported it. Status requests must not be the one to do it."""
    return sys.modules.get("torch")


class TorchBackend:
    def open_pipeline(self, path: Path) -> Any:
        """Read the pipeline into RAM in bfloat16. Nothing goes to the GPU yet."""
        import torch
        from diffusers import Flux2KleinPipeline

        return Flux2KleinPipeline.from_pretrained(path, dtype=torch.bfloat16)

    def free_vram_mb(self) -> int:
        """What the driver says is free on the GPU, whoever uses the rest."""
        import torch

        free, _total = torch.cuda.mem_get_info()
        return free // MIB

    def make_generator(self, seed: int) -> Any:
        import torch

        return torch.Generator("cpu").manual_seed(seed)

    def inference_mode(self) -> AbstractContextManager[Any]:
        import torch

        return torch.inference_mode()

    def empty_cache(self) -> None:
        torch = _torch_if_loaded()
        if torch is not None and torch.cuda.is_available():
            torch.cuda.empty_cache()

    def reserved_mb(self) -> int:
        torch = _torch_if_loaded()
        if torch is None or not torch.cuda.is_available():
            return 0
        return torch.cuda.memory_reserved() // MIB

    def reset_peak(self) -> None:
        torch = _torch_if_loaded()
        if torch is not None and torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()

    def peak_reserved_mb(self) -> int:
        torch = _torch_if_loaded()
        if torch is None or not torch.cuda.is_available():
            return 0
        return torch.cuda.max_memory_reserved() // MIB
