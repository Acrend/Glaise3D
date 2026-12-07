---
title: "ADR 0050: Networks that take turns visit the GPU one way"
description: A network that takes turns on the GPU keeps one copy of its weights in RAM and is never copied back; leaving the GPU drops the GPU copy. Under WSL 2 the copy back ran at 0.9 GB/s.
sidebar:
  label: "0050 One-way visits to the GPU"
---

**Status:** Proposed · **Date:** 2026-12-07

Amends [ADR 0035](0035-int8-convrot-weights-without-comfyui.md), decision 1: the INT8 tensors still
follow the networks, but a network that leaves the GPU is no longer copied back to RAM.

## Context

On a small card the networks of a pipeline take turns on the GPU: the stages of FLUX 3 through
accelerate's model offload hooks, the eight networks of TRELLIS.2 through its own low-VRAM mode.
Both move a network with `module.to("cuda")` before its turn and `module.to("cpu")` after it.

On an RTX 5060 Laptop under WSL 2, copies from pageable RAM to the GPU ran at 12 GB/s, and copies
from the GPU back to pageable RAM at 0.9 GB/s. Every turn of FLUX 3's 4.5 GB encoder therefore cost
about five seconds only to leave the card, and every copy back allocated new RAM: a FLUX 3 Klein
INT8 picture of 1024 x 1024 took 116 to 122 s with 16 steps of about 2 s each, and the worker's
anonymous memory grew from 12.2 to 14.7 GB between two pictures. ComfyUI, which ran the same files
three times faster on that machine, never copies a weight back: inference does not change a weight.

## Decision

- **The SDK keeps one copy of each weight in RAM** (`glaise_worker.offload.CpuHome`). Going to the
  GPU copies the weights there; leaving it points the parameters and buffers back at the copies in
  RAM, which frees the GPU copies. A weight shared by two layers is copied once.
- **The image worker gives FLUX 3's stages their turns with accelerate's own hook**, whose two moves
  go through `CpuHome`, so that diffusers still finds where the pipeline runs.
- **The shape worker makes `to` and `cpu` of each TRELLIS.2 network one-way** (`offload.one_way`),
  since TRELLIS.2 moves its networks itself. A call that also changes the type of the weights does
  what it always did, then the copies in RAM are taken again.
- The weights are not pinned (page-locked). Pinning gave 14 GB/s instead of 12 under WSL 2, took
  58 s to lock FLUX 3's weights, and PyTorch's pinned allocator rounds each tensor up to a power of
  two: 14.9 GB were locked for 10.5 GB of weights.

## Consequences

- Measured on the RTX 5060 Laptop, FLUX 3 Klein INT8, 1024 x 1024, 16 steps: the second picture of
  a run took 35 s instead of 122 s, and the worker's resident memory peaked at 13.4 GB instead of
  20.8 GB, of which 11 GB are pages of the weight files that the system can drop at any time.
- TRELLIS.2 INT8 sampled and decoded a 1024 model in 70 s instead of 85 s once warm, with 4.1 GB of
  anonymous memory instead of 12.9 GB.
- Upstream code that would change a weight in place on the GPU would lose that change when the
  network leaves it. Neither FLUX 3 nor TRELLIS.2 does.

## Alternatives considered

- **Pinned RAM, as ComfyUI does on Windows.** See above: little faster under WSL 2, slow to set up,
  and wasteful with PyTorch's allocator. Registering one large buffer per network with
  `cudaHostRegister` would avoid the waste; it can come later behind `CpuHome`.
- **diffusers' group offloading with CUDA streams.** It overlaps copies with compute, for FLUX 3
  only, and moves every block at every step where the turns keep most of a stage on the card.
