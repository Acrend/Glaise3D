---
title: "ADR 0051: INT8 ConvRot layers multiply in INT8"
description: A quantised layer no longer rebuilds its BF16 weight. Its input is rotated and quantised per row, multiplied by the INT8 weight on the integer tensor cores, and scaled back, as comfy-kitchen does, with the element-wise steps fused by torch.compile.
sidebar:
  label: "0051 INT8 products"
---

**Status:** Proposed · **Date:** 2026-12-07

Amends [ADR 0035](0035-int8-convrot-weights-without-comfyui.md), decision 1 and its consequence
"the weights are rebuilt at each use".

## Context

ADR 0035 rebuilt the BF16 weight of each INT8 ConvRot layer at each use, then ran a BF16 product.
ComfyUI computes the same layers in INT8 (comfy-kitchen's `int8_linear`): since the rotation `H` is
orthogonal and symmetric, `x @ W.T` equals `(x H) @ (q * s).T`. The input is rotated group by group,
quantised per row, multiplied by the INT8 weight `q`, and the INT32 result is scaled by the row
scales of both sides. The weight is never rebuilt.

Measured on an RTX 5060 Laptop (PyTorch 2.11, CUDA 12.8) for a product of 4608 tokens by a
3072 x 9216 layer: 12.3 ms rebuilding the weight, 8.9 ms in INT8 with each element-wise step on its
own, 4.2 ms in INT8 with those steps fused by `torch.compile`; the INT8 product alone takes 3.1 ms.
For 60,000 tokens by 1536 x 6144 (a TRELLIS.2 grid): 38.3, 68.3 and 27.7 ms.

## Decision

- **A quantised layer computes in INT8 on a CUDA device.** `int8_convrot.linear` rotates and
  quantises the input, calls `torch._int_mm`, and scales the result, by chunks of rows so that its
  INT32 and FP32 results stay under 64 MiB whatever the number of tokens.
- **The element-wise steps are fused by `torch.compile`, for dynamic shapes,** compiled once on a
  small input when the first layer runs. Where compiling fails (no C compiler, say), the worker logs
  it and runs them unfused.
- **Only `nn.Linear.forward` is replaced.** A quantised layer's class sits between its own class and
  `nn.Linear`, so that a subclass such as TRELLIS.2's sparse linear layer keeps its `forward` and
  reaches the INT8 one through `super()`. The `weight` property still rebuilds the BF16 weight, for
  code that reads it and on the CPU.
- No new dependency: comfy-kitchen's kernels are not used, `torch.compile` and Triton come with
  PyTorch.

## Consequences

- FLUX 3 Klein INT8, 1024 x 1024, 16 steps: 24 s instead of 35 s for a picture once loaded (with the
  one-way turns proposed by ADR 0050). TRELLIS.2 INT8 sampled and
  decoded a 1024 model in 62 s instead of 70 s.
- The input of each layer is rounded to INT8 too, as in ComfyUI. On random layers the relative error
  of a product went from 0.9 % to 1.2 %; the pictures of the same seeds keep their subject, framing
  and details (mean difference of 5 levels out of 255).
- The first job after the worker starts spends a few seconds compiling the two kernels.

## Alternatives considered

- **Depend on comfy-kitchen.** Its fused CUDA and Triton kernels are faster still, and its wheels
  are built for specific CUDA and Python versions; ADR 0035's reasons stand.
- **Keep the INT8 path unfused.** Simpler, and slower than rebuilding the weight for large grids.
