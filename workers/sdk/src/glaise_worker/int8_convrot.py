"""Weights quantised in INT8 ConvRot, read and run without ComfyUI (ADR 0035).

Model makers publish INT8 ConvRot files for ComfyUI, for example
`black-forest-labs/flux-3-image-klein-comfy` and `Comfy-Org/TRELLIS.2`. They are half the size of
BF16 weights, which is what lets those models run on a card with 8 GB of VRAM. Each quantised
linear layer `P` is three entries of the safetensors file:

- `P.weight`: INT8, `[out, in]`;
- `P.weight_scale`: F32, `[out, 1]`, one scale per row;
- `P.comfy_quant`: UTF-8 JSON, `{"format": "int8_tensorwise", "convrot": true,
  "convrot_groupsize": 256}`.

The weight was rotated before it was quantised: every group of 256 input columns was multiplied by
a normalised regular Hadamard matrix `H` (Kronecker powers of a 4 x 4 regular Hadamard matrix,
divided by the square root of the size). `H` is symmetric and orthogonal, so the original weight
is `(weight * weight_scale)` multiplied group by group by `H` again. Reference: the Apache-2.0
`comfy-kitchen` package (`tensor/int8_utils.py`, `backends/eager/quantization.py`).

The weights stay in INT8 in memory. A quantised layer keeps its class (an `nn.Linear`, or a
subclass such as a sparse linear layer of TRELLIS.2) and gains a `weight` property that rebuilds
the BF16 weight on the GPU at each use: one layer at a time, so the full model is never held in
BF16. The INT8 tensors are buffers, so they follow `module.to(...)` and the usual offload hooks.
`stream` takes a layer's INT8 tensors out of that, to keep them in RAM and copy them to the GPU at
each use: slower, for a model that does not fit on the card.

Like `torch_memory`, this module never imports torch at its top: the functions that need it
import it themselves, and the pure helpers below are tested without it.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

QUANT_SUFFIX = ".comfy_quant"
SCALE_SUFFIX = ".weight_scale"
WEIGHT_SUFFIX = ".weight"
# ComfyUI's own attention hint in some files (`{"attention": "comfy_kitchen_int8"}`): not a weight.
IGNORED_SUFFIXES = (".comfy_attention.config",)

_H4 = ((1, 1, 1, -1), (1, 1, -1, 1), (1, -1, 1, 1), (-1, 1, 1, 1))


def regular_hadamard(size: int) -> list[list[int]]:
    """The regular Hadamard matrix of ConvRot, in +1 and -1, before its normalisation."""
    if size < 4 or size & (size - 1) or (size.bit_length() - 1) % 2:
        raise ValueError(f"A regular Hadamard matrix needs a power of 4, not {size}")
    matrix = [list(row) for row in _H4]
    while len(matrix) < size:
        matrix = [[a * b for a in row for b in small] for row in matrix for small in _H4]
    return matrix


def group_size(raw: bytes | str) -> int:
    """The rotation group of a layer, from its `comfy_quant` entry; refuses any other format."""
    spec = json.loads(raw)
    if spec.get("format") != "int8_tensorwise" or not spec.get("convrot"):
        raise ValueError(f"Not an INT8 ConvRot layer: {spec}")
    size = int(spec.get("convrot_groupsize", 256))
    regular_hadamard(size)  # a power of 4, or this raises
    return size


def quantised_layers(keys: Iterable[str]) -> list[str]:
    """The names of the quantised layers (`P` of `P.comfy_quant`), in file order."""
    return [key[: -len(QUANT_SUFFIX)] for key in keys if key.endswith(QUANT_SUFFIX)]


def is_ignored(key: str) -> bool:
    return key.endswith(IGNORED_SUFFIXES)


# ─── With torch ─────────────────────────────────────────────────────────────────────────────────


class QuantisedWeight:
    """One layer's INT8 weight, its row scales and its rotation group, before it is attached."""

    def __init__(self, q: Any, scale: Any, group: int) -> None:
        if q.dim() != 2 or q.shape[1] % group:
            raise ValueError(f"INT8 weight {tuple(q.shape)} does not split in groups of {group}")
        self.q = q
        self.scale = scale.reshape(q.shape[0], 1)
        self.group = group

    def rows(self, parts: int) -> list[QuantisedWeight]:
        """Split a fused layer (for example q, k and v) into its parts, along the output rows.

        Exact: the scales are per row and the rotation mixes input columns only.
        """
        return [
            QuantisedWeight(q, scale, self.group)
            for q, scale in zip(self.q.chunk(parts), self.scale.chunk(parts), strict=True)
        ]

    def dequantise(self, dtype: Any, device: Any = None) -> Any:
        return dequantise(self.q, self.scale, self.group, dtype, device)

    def plain(self, dtype: Any) -> Any:
        """The original weight in RAM, for a layer kept plain (an embedding table, say).

        The rotation is computed in FP32, then cast: BF16 matrix products are slow on a CPU.
        """
        import torch

        return self.dequantise(torch.float32, "cpu").to(dtype)


def read(
    tensors: Mapping[str, Any], prefix: str = ""
) -> tuple[dict[str, Any], dict[str, QuantisedWeight]]:
    """Split the entries under `prefix` into plain tensors and quantised weights.

    Both are keyed without the prefix; the quantised weights by `P.weight`, as the plain weight
    they stand for would be. `tensors` maps a key to a tensor (a dict, or a safetensors handle
    wrapped in `lazy`).
    """
    keys = [key[len(prefix) :] for key in tensors if key.startswith(prefix)]
    layers = quantised_layers(keys)
    quantised = {
        f"{layer}{WEIGHT_SUFFIX}": QuantisedWeight(
            tensors[f"{prefix}{layer}{WEIGHT_SUFFIX}"],
            tensors[f"{prefix}{layer}{SCALE_SUFFIX}"],
            group_size(bytes(tensors[f"{prefix}{layer}{QUANT_SUFFIX}"].tolist())),
        )
        for layer in layers
    }
    taken = {f"{layer}{suffix}" for layer in layers for suffix in (WEIGHT_SUFFIX, SCALE_SUFFIX)}
    taken |= {f"{layer}{QUANT_SUFFIX}" for layer in layers}
    plain = {
        key: tensors[f"{prefix}{key}"] for key in keys if key not in taken and not is_ignored(key)
    }
    return plain, quantised


class lazy(Mapping):
    """A safetensors handle as a read-only mapping, so that `read` loads only what it uses."""

    def __init__(self, handle: Any) -> None:
        self._handle = handle
        self._keys = list(handle.keys())

    def __getitem__(self, key: str) -> Any:
        return self._handle.get_tensor(key)

    def __iter__(self) -> Iterator[str]:
        return iter(self._keys)

    def __len__(self) -> int:
        return len(self._keys)


_HADAMARD: dict[tuple[int, str, Any], Any] = {}


def hadamard(size: int, device: Any, dtype: Any) -> Any:
    """The normalised rotation of a group, built once per device and type."""
    import torch

    key = (size, str(device), dtype)
    if key not in _HADAMARD:
        matrix = torch.tensor(regular_hadamard(size), dtype=torch.float32) / size**0.5
        _HADAMARD[key] = matrix.to(device=device, dtype=dtype)
    return _HADAMARD[key]


def dequantise(q: Any, scale: Any, group: int, dtype: Any, device: Any = None) -> Any:
    """The original weight: rows scaled, then each group of columns rotated back."""
    device = q.device if device is None else device
    q = q.to(device, non_blocking=True)
    scale = scale.to(device, non_blocking=True)
    out, columns = q.shape
    weight = q.to(dtype) * scale.to(dtype)
    weight = weight.view(out, columns // group, group) @ hadamard(group, device, dtype)
    return weight.view(out, columns)


class Int8Layer:
    """Mixed into the class of a quantised layer: `weight` is rebuilt from INT8 at each use."""

    _int8_group: int
    _int8_dtype: Any
    _int8_ram: tuple[Any, Any] | None  # the INT8 tensors when they are streamed from RAM
    _int8_device: Any  # where a streamed layer computes

    @property
    def weight(self) -> Any:
        if self._int8_ram is not None:
            q, scale = self._int8_ram
            device = self._int8_device
        else:
            q, scale = self.weight_int8, self.weight_int8_scale
            device = q.device
        # A bias follows `module.to(dtype)`; the weight is rebuilt in the same type.
        bias = getattr(self, "bias", None)
        dtype = self._int8_dtype if bias is None else bias.dtype
        return dequantise(q, scale, self._int8_group, dtype, device)


_CLASSES: dict[type, type] = {}


def attach(module: Any, weight: QuantisedWeight, dtype: Any) -> None:
    """Make `module` (an `nn.Linear` or a subclass) compute with `weight`, kept in INT8."""
    if tuple(module.weight.shape) != tuple(weight.q.shape):
        raise ValueError(
            f"INT8 weight {tuple(weight.q.shape)} for a layer of {tuple(module.weight.shape)}"
        )
    original = type(module)
    if original not in _CLASSES:
        _CLASSES[original] = type(f"Int8{original.__name__}", (Int8Layer, original), {})
    del module._parameters["weight"]
    module.__class__ = _CLASSES[original]
    module.register_buffer("weight_int8", weight.q)
    module.register_buffer("weight_int8_scale", weight.scale)
    module._int8_group = weight.group
    module._int8_dtype = dtype
    module._int8_ram = None
    module._int8_device = None


def layers(root: Any) -> list[Any]:
    """The quantised layers under `root`, in the order of `named_modules`."""
    return [module for module in root.modules() if isinstance(module, Int8Layer)]


def int8_bytes(root: Any) -> int:
    """The bytes of INT8 weights and scales under `root`, wherever they are kept."""
    total = 0
    for layer in layers(root):
        q, scale = layer._int8_ram or (layer.weight_int8, layer.weight_int8_scale)
        total += q.numel() * q.element_size() + scale.numel() * scale.element_size()
    return total


def stream(root: Any, device: Any, resident_bytes: int) -> int:
    """Keep the first layers under `root` on the GPU, within `resident_bytes`, and stream the rest.

    A streamed layer keeps its INT8 tensors in RAM, out of `module.to(...)`, and copies them to
    `device` at each use. Returns the number of layers kept resident. `stream(root, device,
    total)` with a large enough budget puts every layer back as a buffer.
    """
    kept = 0
    used = 0
    for layer in layers(root):
        q, scale = layer._int8_ram or (layer.weight_int8, layer.weight_int8_scale)
        size = q.numel() * q.element_size() + scale.numel() * scale.element_size()
        if used + size <= resident_bytes:
            used += size
            kept += 1
            if layer._int8_ram is not None:
                layer.register_buffer("weight_int8", q)
                layer.register_buffer("weight_int8_scale", scale)
                layer._int8_ram = None
        elif layer._int8_ram is None:
            del layer._buffers["weight_int8"]
            del layer._buffers["weight_int8_scale"]
            layer._int8_ram = (q.to("cpu"), scale.to("cpu"))
        layer._int8_device = device
    return kept
