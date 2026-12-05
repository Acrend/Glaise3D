"""GPU memory helpers: they never import torch, and use one that the worker already imported."""

from __future__ import annotations

import sys
import types

import pytest

from glaise_worker import gpu, torch_memory
from glaise_worker.protocol import GpuReport

MIB = 1024 * 1024


class FakeCuda:
    def __init__(self, available: bool) -> None:
        self.available = available
        self.calls: list[str] = []

    def is_available(self) -> bool:
        return self.available

    def mem_get_info(self):
        return 3000 * MIB + 5, 24000 * MIB

    def get_device_name(self):
        return "Torch GPU"

    def empty_cache(self) -> None:
        self.calls.append("empty_cache")

    def memory_reserved(self) -> int:
        return 1500 * MIB + 7

    def set_per_process_memory_fraction(self, fraction: float) -> None:
        self.calls.append(f"cap {fraction:.3f}")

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
    assert torch_memory.gpu_report() is None
    assert torch_memory.free_vram_mb() == 0
    assert torch_memory.reserved_mb() == 0
    assert torch_memory.peak_reserved_mb() == 0
    torch_memory.empty_cache()
    torch_memory.reset_peak()
    assert "torch" not in sys.modules


def test_with_torch_and_a_gpu_the_figures_are_in_mebibytes(monkeypatch):
    cuda = install_torch(monkeypatch, available=True)
    assert gpu.report() == GpuReport(name="Torch GPU", vram_total_mb=24000, vram_free_mb=3000)
    assert torch_memory.free_vram_mb() == 3000
    assert torch_memory.reserved_mb() == 1500
    assert torch_memory.peak_reserved_mb() == 2500
    torch_memory.empty_cache()
    torch_memory.reset_peak()
    assert cuda.calls == ["empty_cache", "reset_peak"]


def test_the_budget_becomes_a_share_of_the_card_that_pytorch_may_reserve(monkeypatch):
    cuda = install_torch(monkeypatch, available=True)
    torch_memory.cap_vram(12000)  # half of the 24000 MiB of the card
    torch_memory.cap_vram(48000)  # more than the card: the whole card
    torch_memory.cap_vram(0)
    torch_memory.cap_vram(None)
    assert cuda.calls == ["cap 0.500", "cap 1.000", "cap 0.010", "cap 1.000"]


def test_capping_before_torch_is_imported_does_nothing(no_torch):
    torch_memory.cap_vram(12000)
    assert "torch" not in sys.modules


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


def test_smi_reports_the_default_card_and_caches_for_two_seconds(no_torch, monkeypatch):
    now = [10.0]
    calls = []

    def run(command, **_kwargs):
        calls.append(command)
        return types.SimpleNamespace(stdout="Driver GPU, 16384, 10000\nOther GPU, 8000, 100\n")

    monkeypatch.setattr(gpu, "_observed_at", float("-inf"))
    monkeypatch.setattr(gpu, "_observed", None)
    monkeypatch.setattr(gpu.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(gpu.shutil, "which", lambda binary: f"/bin/{binary}")
    monkeypatch.setattr(gpu.subprocess, "run", run)
    assert gpu.report() == GpuReport(name="Driver GPU", vram_total_mb=16384, vram_free_mb=10000)
    now[0] += 1.99
    assert gpu.report() is not None
    assert calls == [
        [
            "/bin/nvidia-smi",
            "--query-gpu=name,memory.total,memory.free",
            "--format=csv,noheader,nounits",
        ]
    ]
    now[0] += 0.02
    monkeypatch.setattr(gpu.shutil, "which", lambda _binary: None)
    assert gpu.report() is None
