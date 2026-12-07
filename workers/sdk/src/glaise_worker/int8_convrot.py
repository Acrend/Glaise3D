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

The weights stay in INT8 in memory, and on a GPU they are computed in INT8 too, as ComfyUI does:
since `H` is orthogonal, `x @ W.T` equals `(x H) @ (weight * weight_scale).T`, so each input row is
rotated, quantised to INT8 with its own scale, multiplied by the INT8 weight on the integer tensor
cores (`torch._int_mm`), and the INT32 result is scaled back (`linear`). The weight is never
rebuilt. A quantised layer keeps its class (an `nn.Linear`, or a subclass such as a sparse linear
layer of TRELLIS.2, whose `forward` reaches `nn.Linear.forward` through `super()`): only that
`nn.Linear.forward` is replaced. Its `weight` property still rebuilds the BF16 weight, for code
that reads it and for the CPU. The INT8 tensors are buffers, so they follow `module.to(...)` and
the usual offload hooks. `stream` takes a layer's INT8 tensors out of that, to keep them in RAM
and copy them to the GPU at each use: slower, for a model that does not fit on the card.

Like `torch_memory`, this module never imports torch at its top: the functions that need it
import it themselves, and the pure helpers below are tested without it.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

log = logging.getLogger(__name__)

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


# Rows of one INT8 product: its INT32 and FP32 results stay under 64 MiB each, whatever the
# number of tokens (a TRELLIS.2 grid of 1024 has hundreds of thousands).
CHUNK_BYTES = 64 * 1024 * 1024


def linear(x: Any, q: Any, scale: Any, group: int, bias: Any = None) -> Any:
    """`x @ W.T + bias` for the ConvRot weight `W`, computed in INT8 on a CUDA device.

    The activations are rotated group by group, quantised per row (dynamic, symmetric), and
    multiplied by the INT8 weight; the INT32 result is scaled by the row scales of both sides.
    This is comfy-kitchen's `int8_linear`, done in bounded chunks of rows.
    """
    import torch

    columns = x.shape[-1]
    rows_out = q.shape[0]
    flat = x.reshape(-1, columns)
    total = flat.shape[0]
    out = torch.empty((total, rows_out), dtype=x.dtype, device=x.device)
    rotation = hadamard(group, x.device, x.dtype)
    weight_t = q.t()  # [in, out], column-major: the layout cuBLASLt wants for INT8
    weight_scale = scale.reshape(1, rows_out).to(torch.float32)
    quantise, rescale = _kernels()
    step = max(32, CHUNK_BYTES // (rows_out * 4) // 32 * 32)
    for start in range(0, total, step):
        part = flat[start : start + step]
        count = part.shape[0]
        quantised, row_scale = quantise(part, rotation)
        # cuBLASLt multiplies INT8 matrices of at least 32 rows (comfy-kitchen pads to 32 too).
        padded = max(32, -(-count // 32) * 32)
        if padded != count:
            quantised = torch.nn.functional.pad(quantised, (0, 0, 0, padded - count))
        product = torch._int_mm(quantised, weight_t)[:count]
        out[start : start + count] = rescale(product, row_scale, weight_scale, x.dtype)
    if bias is not None:
        out += bias.to(out.dtype)
    return out.reshape(*x.shape[:-1], rows_out)


def rotate_and_quantise(x: Any, rotation: Any) -> tuple[Any, Any]:
    """Rows of `x` rotated by groups, then in INT8 with one FP32 scale per row."""
    import torch

    rows, columns = x.shape
    group = rotation.shape[0]
    rotated = (x.reshape(rows, columns // group, group) @ rotation).reshape(rows, columns).float()
    row_scale = rotated.abs().amax(dim=1, keepdim=True).div(127.0).clamp(min=1e-30)
    return (rotated / row_scale).round().clamp(-128.0, 127.0).to(torch.int8), row_scale


def rescale(product: Any, row_scale: Any, weight_scale: Any, dtype: Any) -> Any:
    """The INT32 product back to real values, in the type of the activations."""
    import torch

    return (product.to(torch.float32) * (row_scale * weight_scale)).to(dtype)


_KERNELS: list[tuple[Any, Any]] = []


def _kernels() -> tuple[Any, Any]:
    """The two element-wise steps, fused by `torch.compile` where it works, as they are elsewhere.

    Unfused, each step reads and writes the activations several times, and the INT8 product
    ends up slower than a BF16 one; fused, it is two to three times faster (RTX 5060 Laptop).
    Shapes change with every prompt and grid, so the kernels are compiled for dynamic shapes.
    """
    if not _KERNELS:
        import torch

        try:
            fused = (
                torch.compile(rotate_and_quantise, dynamic=True),
                torch.compile(rescale, dynamic=True),
            )
            # Compile now, on a small input, so that a machine without a compiler falls back
            # here rather than in the middle of a job.
            probe = torch.zeros((32, 256), dtype=torch.bfloat16, device="cuda")
            quantised, row_scale = fused[0](probe, hadamard(256, probe.device, probe.dtype))
            fused[1](quantised[:, :32].to(torch.int32), row_scale, row_scale.t(), probe.dtype)
            _KERNELS.append(fused)
        except Exception as error:
            log.warning("INT8 layers run unfused: torch.compile failed (%s)", error)
            _KERNELS.append((rotate_and_quantise, rescale))
    return _KERNELS[0]


class Int8Layer:
    """Mixed into the class of a quantised layer: `weight` is rebuilt from INT8 when read."""

    _int8_group: int
    _int8_dtype: Any
    _int8_ram: tuple[Any, Any] | None  # the INT8 tensors when they are streamed from RAM
    _int8_device: Any  # where a streamed layer computes

    def int8_tensors(self) -> tuple[Any, Any, Any]:
        """The INT8 weight, its row scales and the device to compute on."""
        if self._int8_ram is not None:
            q, scale = self._int8_ram
            return q, scale, self._int8_device
        return self.weight_int8, self.weight_int8_scale, self.weight_int8.device

    @property
    def weight(self) -> Any:
        q, scale, device = self.int8_tensors()
        # A bias follows `module.to(dtype)`; the weight is rebuilt in the same type.
        bias = getattr(self, "bias", None)
        dtype = self._int8_dtype if bias is None else bias.dtype
        return dequantise(q, scale, self._int8_group, dtype, device)


_LINEAR: list[type] = []


def _int8_linear_class() -> type:
    """`nn.Linear` with its `forward` computed in INT8: built once, when torch is first needed."""
    if not _LINEAR:
        import torch

        class Int8Linear(Int8Layer, torch.nn.Linear):
            def forward(self, input: Any) -> Any:
                q, scale, device = self.int8_tensors()
                if not input.is_cuda or not input.is_floating_point():
                    return torch.nn.functional.linear(input, self.weight, self.bias)
                q = q.to(device, non_blocking=True)
                scale = scale.to(device, non_blocking=True)
                return linear(input, q, scale, self._int8_group, self.bias)

        _LINEAR.append(Int8Linear)
    return _LINEAR[0]


_CLASSES: dict[type, type] = {}


def attach(module: Any, weight: QuantisedWeight, dtype: Any) -> None:
    """Make `module` (an `nn.Linear` or a subclass) compute with `weight`, kept in INT8."""
    if tuple(module.weight.shape) != tuple(weight.q.shape):
        raise ValueError(
            f"INT8 weight {tuple(weight.q.shape)} for a layer of {tuple(module.weight.shape)}"
        )
    import torch

    original = type(module)
    if original not in _CLASSES:
        base = _int8_linear_class()
        # A subclass keeps its own `forward`; its `super().forward` now reaches the INT8 one,
        # which sits between it and `nn.Linear` in the method resolution order.
        _CLASSES[original] = (
            base
            if original is torch.nn.Linear
            else type(f"Int8{original.__name__}", (original, base), {})
        )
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
