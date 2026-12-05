"""Everything that touches PyTorch or diffusers, behind one small object.

`torch`, `diffusers` and `huggingface_hub` are imported inside the methods that use them, never at
the top of a module. Building the manifest, answering a status request and running the unit tests
then need none of them: importing torch takes seconds and loads CUDA. The worker receives a
backend, and the tests give it a fake one.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

from glaise_worker import torch_memory


class TorchBackend:
    def open_pipeline(self, path: Path) -> Any:
        """Read the pipeline into RAM in bfloat16. Nothing goes to the GPU yet."""
        import torch
        from diffusers import Flux2KleinPipeline

        return Flux2KleinPipeline.from_pretrained(path, dtype=torch.bfloat16)

    def make_generator(self, seed: int) -> Any:
        import torch

        return torch.Generator("cpu").manual_seed(seed)

    def inference_mode(self) -> AbstractContextManager[Any]:
        import torch

        return torch.inference_mode()

    # The memory figures are the SDK's: they answer 0 until torch was imported, so a status
    # request never loads it.
    def free_vram_mb(self) -> int:
        return torch_memory.free_vram_mb()

    def empty_cache(self) -> None:
        torch_memory.empty_cache()

    def reserved_mb(self) -> int:
        return torch_memory.reserved_mb()

    def reset_peak(self) -> None:
        torch_memory.reset_peak()

    def peak_reserved_mb(self) -> int:
        return torch_memory.peak_reserved_mb()
