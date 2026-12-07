---
title: "ADR 0046: An export gives the same file twice"
description: The shape export runs PyTorch's deterministic kernels and a CuMesh patched to sort its adjacency lists, so that the same latent and settings give the same GLB while the worker runs.
sidebar:
  label: "0046 Same export, same file"
---

**Status:** Proposed · **Date:** 2026-12-07

## Context

The bench of 7 December exported the same latent twice with the same settings: the triangle count
changed (fox: 484,045 then 487,735) and so did every byte of the file, even with no cleaning step.
A user who exports again with one setting changed cannot tell what that setting did, and no test
can check an export's output.

Hashing the data after each stage of two exports of one latent found where they part. Decoding
the latent, closing the small holes and rebuilding the surface give the same data every time. The
first CuMesh simplification does not. Two causes, both additions of floats in an order the GPU
chooses:

- **CuMesh** fills its adjacency lists (the triangles around a vertex, and the edges and boundary
  edges around it) with atomic counters, so the order inside each list changes from run to run.
  The simplification sums each vertex's quadric over that list: it rounds differently, other
  edges collapse, and the meshes part. The UV charts sum their perimeters with float atomics.
- **PyTorch's `index_add_`** on the GPU adds with atomics. The export smooths the mesh before
  cutting the UV layout (`smooth`) and averages normals (`vertex_normals`) with it. Given the same
  mesh three times, `smooth` gave three different results.

The random draws of the export (colour families of the projection, samples of the
straightening) were already seeded.

## Decision

- **CuMesh is patched in the image** (`docker/workers/patches/cumesh-same-result-every-run.patch`):
  each adjacency list is sorted after it is filled, and each chart's perimeter is summed over its
  sorted edges. The results are upstream's up to rounding. The patch is dropped when upstream does
  the same.
- **An export runs PyTorch's deterministic kernels** (`export.same_result_every_run`), and the
  image sets the fixed cuBLAS workspace they need. A kernel without a deterministic version logs a
  warning rather than failing the export. The setting is restored after the export: generation
  keeps its faster kernels.
- **The promise is for one run of the 3D worker**: the same latent and settings give the same
  GLB, byte for byte, as long as the worker has not restarted (see below for why not beyond).

## Consequences

- Measured on the reference machine (RTX 5090) with one latent of a 1536 grid and the all-round
  preset, in a standalone container of the patched image. Before: two exports gave 462,948 and
  463,566 triangles and two files. After: in each process, every export of the latent gave the
  same GLB, byte for byte (three all-round exports in a row, twice; two game exports in a row).
- **What remains: the tuning of FlexGEMM's kernels.** The sparse convolutions that decode the
  latent are Triton kernels; the first time a process meets a size, FlexGEMM times several tile
  sizes and keeps the fastest. A tile of another depth adds in another order, so the decoded mesh
  differs in its last bits, and so does the file. The choice is kept for the life of the process
  (in `/tmp`, a tmpfs in the Compose files): exports in one run of the worker agree, and an export
  after a restart may not. Six processes started afresh decoded the latent in three versions:
  three of them agreed (482,542 triangles in the all-round file), two others agreed with each
  other (483,454), one stood alone (482,286). Keeping the tuning between runs (a file in a volume,
  one per GPU model) would close this; it is left for a separate change.
- Not promised either: the same file on another GPU model, driver or image version. Generation is
  not covered: sampling a latent twice with the same seed is a separate question.
- Warm all-round exports took 24 to 27 s after the change, against 36 s before it, on a machine
  shared with other jobs: no slowdown shows.
- Moving `CUMESH_REF` means checking that the patch still applies (the build fails if it does
  not) and is still needed.
