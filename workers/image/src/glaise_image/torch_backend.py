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

from glaise_worker import gpu, torch_memory

from . import flux2, flux3, qwen


class TorchBackend:
    def open_pipeline(self, path: Path) -> Any:
        """Read the pipeline into RAM in bfloat16. Nothing goes to the GPU yet."""
        return flux2.open_pipeline(path)

    def open_nf4(self, path: Path, vram_budget_mb: int | None) -> Any:
        return flux2.open_nf4(path, vram_budget_mb)

    def open_flux2_variant(self, path: Path, checkpoint: Path, encoder: Path | None) -> Any:
        return flux2.open_file_variant(path, checkpoint, encoder)

    def open_flux3(self, path: Path, pup: Path, checkpoint: Path | None) -> Any:
        return flux3.open_pipeline(path, pup, checkpoint)

    def open_flux3_int8(self, path: Path, comfy: Path, pup: Path | None) -> Any:
        return flux3.open_int8_pipeline(path, comfy, pup)

    def open_qwen(self, path: Path) -> Any:
        return qwen.open_pipeline(path)

    def make_generator(self, seed: int) -> Any:
        import torch

        return torch.Generator("cpu").manual_seed(seed)

    def inference_mode(self) -> AbstractContextManager[Any]:
        import torch

        return torch.inference_mode()

    # The memory figures are the SDK's: they answer 0 until torch was imported, so a status
    # request never loads it. The free VRAM is the driver's, for the whole card.
    def free_vram_mb(self) -> int:
        return gpu.free_vram_mb()

    def empty_cache(self) -> None:
        torch_memory.empty_cache()

    def reserved_mb(self) -> int:
        return torch_memory.reserved_mb()

    def reset_peak(self) -> None:
        torch_memory.reset_peak()

    def peak_reserved_mb(self) -> int:
        return torch_memory.peak_reserved_mb()
