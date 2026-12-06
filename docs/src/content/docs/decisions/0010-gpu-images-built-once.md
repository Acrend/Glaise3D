---
title: "ADR 0010: GPU images built once, for three GPU generations"
description: Compiled extensions are built once as wheels for RTX 30, 40 and 50; images are multi-stage and published per release.
sidebar:
  label: "0010 GPU images"
---

**Status:** Accepted · partly done (note below) · **Date:** 2026-12-04

## Context

Measured on the prototype: the first build takes about thirty minutes, the 3D and rig worker
images weigh 34.8 GB and 47.6 GB, and they only run on the RTX 50 series because their extensions
are compiled for that architecture alone. The causes are detailed on the
[images and build times](../architecture/images-and-builds.md) page.

## Decision

1. Compile each CUDA extension **once**, as a wheel, for a pinned combination of Python, PyTorch
   and CUDA and for the three target architectures (RTX 30, 40 and 50). Publish the wheels with
   the release.
2. Make every worker image **multi-stage**: compilers in a build stage, a slim run stage.
3. Mount **build caches** for packages and compilers.
4. Start workers from a **shared base** wherever they can use the same PyTorch version.
5. **Publish images** to the GitHub Container Registry for each release.
6. Forbid build flags that depend on the build machine, such as `-march=native`.

## Consequences

- In user mode nothing is compiled. In developer mode a worker build is mostly downloads.
- Compiling for three architectures takes longer than for one, but it happens once per release,
  on a maintainer-controlled runner, not on each user's machine.
- A wheel build and a place to publish wheels have to be maintained.
- Publishing an image requires checking the licence of everything inside it
  ([ADR 0004](0004-apache-2-0-and-model-licences-as-data.md)). Workers that cannot be published
  remain local builds.

## Alternatives considered

- **Keep compiling during `docker build`.** Simple, and the reason for the thirty minutes.
- **One image per GPU generation.** Three times the storage and a choice users can get wrong.
- **Wait for upstream wheels.** Some now exist; several research extensions never will have any.

## Not done yet (2026-12-06)

Points 2, 3, 5 and 6 are done: the images are multi-stage, mount build caches, are published to the
GitHub Container Registry by the release, and no build flag depends on the build machine. The
extensions are compiled once for the three architectures, inside a build stage of each image.

- **Point 1, wheels published with the release:** not done. The extensions are compiled when an
  image is built ([images and build times](../architecture/images-and-builds.md)).

- **Point 4, a shared base:** not done. No base image with PyTorch is shared: each Dockerfile
  installs its own environment.

- **A maintainer-controlled runner:** not done. The images are built on runners hosted by GitHub.
