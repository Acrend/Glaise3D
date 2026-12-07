---
title: "ADR 0053: The judge runs the llama.cpp build its authors publish"
description: The judge image unpacks llama.cpp's own Linux build for CUDA 12.8 at the pinned release instead of compiling it, which takes half an hour off a build from the sources.
sidebar:
  label: "0053 Published llama.cpp"
---

**Status:** Proposed · **Date:** 2026-12-07

Amends [ADR 0019](0019-the-judge-is-a-worker-around-llama-cpp.md), decision 5: llama.cpp is no
longer compiled in the image. Everything else in that record stays, the pinned release included.

## Context

ADR 0019 compiled llama.cpp in the judge image, at a pinned commit, for the RTX 30, 40 and 50
series, because no published build covered the three at once. It was the longest compilation of a
build from the sources once flash-attn and natten came as wheels
([#101](https://github.com/Acrend/Glaise3D/pull/101)): 29 minutes on four processors and 8 GB,
measured cold ([images and builds](../architecture/images-and-builds.md)).

llama.cpp now publishes a Linux build for CUDA 12.8 with each release, including b12722, the release
Glaise3D pins. Upstream compiles it with its default list of architectures, which holds device code
for 8.6, 8.9 and 12.0 (read with `cuobjdump`), the three Glaise3D targets, and more. It links
against cuBLAS, the CUDA runtime, OpenSSL and OpenMP, which the run stage of the judge image
already has. Its licence is MIT, as before.

## Decision

- **The judge image unpacks `llama-b12722-bin-ubuntu-cuda-12.8-x64.tar.gz`** from the release
  page of llama.cpp, pinned by the SHA-256 GitHub publishes for it (`ADD --checksum`). It keeps
  `llama-server`, the libraries beside it and the licence, in `/opt/llama`.
- **The release stays pinned.** Moving it is still a change to test on a GPU, now a change of a
  file name and a checksum.
- This is the way out [ADR 0010](0010-gpu-images-built-once.md) already names: an upstream build
  where one exists, a compilation in the image where none does.

## Consequences

- A build from the sources compiles nothing for the judge, and `scripts/build-images.sh` sizes
  only the shape image. The judge job of a release no longer compiles.
- The server loads its CPU and CUDA backends from its own folder at start (upstream builds with
  `GGML_BACKEND_DL`): the CPU backend fits the processor it runs on, where ours was built for a
  baseline one.
- If a later release we want has no build for the CUDA version of the image, or drops one of the
  three architectures, the judge goes back to compiling it for that release.
