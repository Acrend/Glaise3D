"""Weights that live in RAM and visit the GPU one way: they are never copied back.

A network that takes turns on a small card goes to the GPU for its step and leaves it after. The
usual way, `module.to("cuda")` then `module.to("cpu")`, copies every weight back to RAM at the end
of each turn. Copies from the GPU to pageable RAM are slow, and much slower under WSL 2: on an
RTX 5060 Laptop they ran at 0.9 GB/s against 12 GB/s the other way, so a turn of FLUX 3's 4.5 GB
encoder cost five seconds just to leave the card. Each copy back also allocates new RAM, and the
old copies are not always given back at once, which inflates the peak.

ComfyUI keeps one copy of each weight in RAM instead and only copies it to the GPU: inference
never changes a weight, so leaving the GPU is simply dropping the GPU copy and pointing back at
the copy in RAM. `CpuHome` does that for one module.

Like `torch_memory`, this module never imports torch at its top.
"""

from __future__ import annotations

from typing import Any


class CpuHome:
    """The parameters and buffers of `module`, kept in RAM, sent to a device on demand."""

    def __init__(self, module: Any) -> None:
        self.module = module
        # (owner, "_parameters" or "_buffers", name, tensor in RAM), each tensor read once.
        self._slots: list[tuple[Any, str, str, Any]] = []
        self.device: Any = None  # where the weights are now: None for RAM
        home: dict[int, Any] = {}
        for owner in module.modules():
            for kind in ("_parameters", "_buffers"):
                for name, tensor in getattr(owner, kind).items():
                    if tensor is None:
                        continue
                    if id(tensor) not in home:  # a weight shared by two layers stays one
                        data = tensor.data if kind == "_parameters" else tensor
                        home[id(tensor)] = data.to("cpu")
                    self._slots.append((owner, kind, name, home[id(tensor)]))
        self.to_ram()

    def to_device(self, device: Any) -> None:
        """Copy every weight to `device`. A weight shared by two layers is copied once."""
        copies: dict[int, Any] = {}
        for owner, kind, name, in_ram in self._slots:
            if id(in_ram) not in copies:
                copies[id(in_ram)] = in_ram.to(device, non_blocking=True)
            self._point(owner, kind, name, copies[id(in_ram)])
        self.device = device

    def to_ram(self) -> None:
        """Point each weight back at its copy in RAM: nothing is copied, the GPU copies go."""
        for owner, kind, name, in_ram in self._slots:
            self._point(owner, kind, name, in_ram)
        self.device = None

    @staticmethod
    def _point(owner: Any, kind: str, name: str, tensor: Any) -> None:
        if kind == "_parameters":
            owner._parameters[name].data = tensor
        else:
            owner._buffers[name] = tensor


def one_way(module: Any) -> CpuHome:
    """Make `module.to(device)` and `module.cpu()` move its weights one way, through `CpuHome`.

    For upstream code that moves a network itself (TRELLIS.2 calls `.to(device)` before a step
    and `.cpu()` after it). Only moves between devices change: a call that also changes the type
    of the weights does what it always did, then the copies in RAM are taken again.
    """
    import torch

    home = CpuHome(module)

    def to(*args: Any, **kwargs: Any) -> Any:
        device, dtype, _, _ = torch._C._nn._parse_to(*args, **kwargs)
        if dtype is not None or device is None:
            torch.nn.Module.to(module, *args, **kwargs)
            home.__init__(module)  # the weights changed: read them again
        elif device.type == "cpu":
            home.to_ram()
        else:
            home.to_device(device)
        return module

    # Instance attributes win over the methods of the class, for this module only.
    object.__setattr__(module, "to", to)
    object.__setattr__(module, "cpu", lambda: to("cpu"))
    object.__setattr__(module, "cuda", lambda device=None: to(device or "cuda"))
    return home
