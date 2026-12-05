"""GPU memory helpers: they never import torch, and use one that the worker already imported."""

from __future__ import annotations

import sys
import types

import pytest

from glaise_worker import torch_memory

MIB = 1024 * 1024


class FakeCuda:
    def __init__(self, available: bool) -> None:
        self.available = available
        self.calls: list[str] = []

    def is_available(self) -> bool:
        return self.available

    def mem_get_info(self):
        return 3000 * MIB + 5, 24000 * MIB

    def empty_cache(self) -> None:
        self.calls.append("empty_cache")

    def memory_reserved(self) -> int:
        return 1500 * MIB + 7

    def reset_peak_memory_stats(self) -> None:
        self.calls.append("reset_peak")

    def max_memory_reserved(self) -> int:
        return 2500 * MIB + 9


def install_torch(monkeypatch, available: bool) -> FakeCuda:
    cuda = FakeCuda(available)
    module = types.ModuleType("torch")
    module.cuda = cuda
    monkeypatch.setitem(sys.modules, "torch", module)
    return cuda


@pytest.fixture
def no_torch(monkeypatch):
    monkeypatch.delitem(sys.modules, "torch", raising=False)


def test_before_torch_is_imported_everything_answers_zero_and_nothing_is_imported(no_torch):
    assert torch_memory.free_vram_mb() == 0
    assert torch_memory.reserved_mb() == 0
    assert torch_memory.peak_reserved_mb() == 0
    torch_memory.empty_cache()
    torch_memory.reset_peak()
    assert "torch" not in sys.modules


def test_with_torch_and_a_gpu_the_figures_are_in_mebibytes(monkeypatch):
    cuda = install_torch(monkeypatch, available=True)
    assert torch_memory.free_vram_mb() == 3000
    assert torch_memory.reserved_mb() == 1500
    assert torch_memory.peak_reserved_mb() == 2500
    torch_memory.empty_cache()
    torch_memory.reset_peak()
    assert cuda.calls == ["empty_cache", "reset_peak"]


def test_with_torch_but_no_gpu_the_figures_are_zero_and_nothing_is_called(monkeypatch):
    cuda = install_torch(monkeypatch, available=False)
    assert torch_memory.free_vram_mb() == 0
    assert torch_memory.reserved_mb() == 0
    assert torch_memory.peak_reserved_mb() == 0
    torch_memory.empty_cache()
    torch_memory.reset_peak()
    assert cuda.calls == []


def test_a_torch_that_is_still_being_imported_counts_as_absent(monkeypatch):
    # Another thread is in the middle of `import torch`: the module exists but is still empty.
    monkeypatch.setitem(sys.modules, "torch", types.ModuleType("torch"))
    assert torch_memory.free_vram_mb() == 0
    assert torch_memory.reserved_mb() == 0
    torch_memory.empty_cache()
