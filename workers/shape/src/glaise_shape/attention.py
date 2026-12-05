"""Attention over TRELLIS.2's sparse tensors with PyTorch's own kernel.

TRELLIS.2 runs the attention of its sparse transformers through xformers or flash-attn only.
Both are compiled packages tied to one PyTorch version and to GPU generations: the prototype had
to patch xformers to make it start on an RTX 50, and building flash-attn took seven minutes. What
they are needed for is attention over a *batch* of sequences of different lengths. Glaise3D
generates one model at a time, and TRELLIS.2 runs the guided and the unguided predictions as two
separate calls, so every batch holds exactly one sequence: plain
`torch.nn.functional.scaled_dot_product_attention` does the same computation, with the kernels
PyTorch ships for every GPU it supports.

`install()` puts this function in place of TRELLIS.2's. It keeps upstream's three call shapes.
A batch of several sequences still works: the sequences are attended one after the other.

Dense attention (the sparse-structure model) needs no replacement: TRELLIS.2 has an `sdpa`
backend for it, chosen by `ATTN_BACKEND=sdpa` in the environment before `trellis2` is imported.
"""

from __future__ import annotations

from typing import Any


def install() -> None:
    """Replace TRELLIS.2's sparse attention. Call it once, before a model runs."""
    from trellis2.modules.sparse.attention import full_attn, modules

    # `modules` imported the function by name, so both references are replaced.
    full_attn.sparse_scaled_dot_product_attention = sparse_attention
    modules.sparse_scaled_dot_product_attention = sparse_attention


def sparse_attention(*args: Any, **kwargs: Any) -> Any:
    """Same contract as `trellis2.modules.sparse.attention.sparse_scaled_dot_product_attention`.

    One argument: `qkv`, a sparse tensor of [T, 3, H, C]. Two: `q` and `kv` ([T, 2, H, C]).
    Three: `q`, `k`, `v`. Each of them is a sparse tensor (features of every sequence of the batch
    stacked along the first axis, `layout` giving the slice of each sequence) or a dense tensor
    with a batch axis ([N, L, ...]). The result has the kind and the layout of `q`.
    """
    import torch

    names = {1: ["qkv"], 2: ["q", "kv"], 3: ["q", "k", "v"]}[len(args) + len(kwargs)]
    given = dict(zip(names, args, strict=False)) | kwargs

    if "qkv" in given:
        query = given["qkv"]
        q, k, v = (_Sequences(query, part) for part in (0, 1, 2))
    elif "kv" in given:
        query = given["q"]
        q = _Sequences(query)
        k, v = (_Sequences(given["kv"], part) for part in (0, 1))
    else:
        query = given["q"]
        q, k, v = (_Sequences(given[name]) for name in ("q", "k", "v"))

    outputs = [_attend(q.take(i), k.take(i), v.take(i)) for i in range(q.count)]
    if q.sparse:
        return query.replace(torch.cat(outputs, dim=0))
    return torch.stack(outputs, dim=0)


class _Sequences:
    """The sequences of one argument, sparse or dense, optionally one part of a packed tensor."""

    def __init__(self, tensor: Any, part: int | None = None) -> None:
        # Not `layout`: every torch.Tensor has one (torch.strided), a dense tensor has no `feats`.
        self.sparse = hasattr(tensor, "feats")
        self.part = part
        if self.sparse:
            self.feats = tensor.feats
            self.slices = list(tensor.layout)
            self.count = len(self.slices)
        else:
            self.feats = tensor
            self.count = tensor.shape[0]

    def take(self, index: int) -> Any:
        """Sequence `index` as [L, H, C]."""
        sequence = self.feats[self.slices[index]] if self.sparse else self.feats[index]
        return sequence if self.part is None else sequence[:, self.part]


def _attend(q: Any, k: Any, v: Any) -> Any:
    """Attention of one sequence. [L, H, C] in and out; PyTorch wants [H, L, C]."""
    from torch.nn.functional import scaled_dot_product_attention

    out = scaled_dot_product_attention(
        q.transpose(0, 1).unsqueeze(0),
        k.transpose(0, 1).unsqueeze(0),
        v.transpose(0, 1).unsqueeze(0),
    )
    return out.squeeze(0).transpose(0, 1)
