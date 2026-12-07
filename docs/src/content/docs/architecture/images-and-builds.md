---
title: Images and build times
description: Why the prototype takes about thirty minutes to build, what its images weigh, and the plan to make builds short and portable across GPU generations.
sidebar:
  order: 4
---

The prototype's first build takes about thirty minutes on a 28-thread machine, and it only works
on that machine's GPU generation. This page explains why and what the rewrite does about it.

## What was measured

Sizes of the prototype's images, read with `docker images` on 4 December 2026:

| Image | Size | Base | Compiled from source during the build |
| --- | --- | --- | --- |
| gateway | 367 MB | `python:3.12-slim` | nothing |
| judge | 4.5 GB | CUDA 13.1 runtime (multi-stage) | llama.cpp with CUDA |
| image worker | 12.1 GB | `python:3.12-slim` | nothing: PyTorch wheels bring their own CUDA libraries |
| 3D worker | 34.8 GB | CUDA 12.8 cuDNN **devel** | nvdiffrast, nvdiffrec, CuMesh, FlexGEMM, o-voxel, natten |
| rig worker | 47.6 GB | CUDA 12.8 cuDNN **devel** | flash-attn, plus two Python environments with PyTorch and Blender each |

The gateway and the image worker are indeed simple images. The time goes into the other three.

Three of the rewrite's seven images, read the same way on 5 December 2026 (the judge, rig,
animation and assembly images were not measured for this page):

| Image | Size | Base | Compiled from source during the build |
| --- | --- | --- | --- |
| application (control plane and interface) | 137 MB | `debian:13-slim` | the application itself, in a build stage |
| image worker | 11.4 GB | `python:3.12-slim` | nothing |
| 3D worker | 12.1 GB | `python:3.12-slim` | CuMesh, FlexGEMM, o-voxel, in a build stage |

The 3D worker went from 34.8 to 12.1 GB by keeping the CUDA toolkit in a build stage, and from six
compiled extensions to three by doing without nvdiffrast, nvdiffrec and a compiled attention
library ([ADR 0017](../decisions/0017-shape-worker-of-free-software.md)). Its three extensions
compile in four to five minutes on the reference machine, for RTX 30, 40 and 50 at once, and only
again when the worker's dependencies change. They are still compiled locally: publishing them as
wheels (step 1 below) is not done. CuMesh is compiled with a small patch of Glaise3D's, so that the
same mesh gives the same result on every run
([ADR 0046](../decisions/0046-an-export-gives-the-same-file-twice.md)).

## Why it is slow

1. **CUDA extensions are compiled from source.** Research code rarely ships binaries, and the
   published wheels of some libraries had no kernels for the RTX 50 series. One extension alone,
   flash-attn, took 432 seconds in a logged rebuild; the 3D worker compiles six.
2. **The images are huge.** Two of them keep the full CUDA development toolkit at run time, on top
   of PyTorch wheels that already contain the CUDA runtime. The rig worker holds two complete
   Python environments. Writing and unpacking 35 to 48 GB of layers takes minutes by itself.
3. **Nothing is cached between builds.** Package caches are disabled and no build cache is
   mounted. Changing one early line downloads and compiles everything after it again.
4. **Each image is one long chain.** A single stage means no step can be reused by another image
   or built in parallel.

It is also not portable: the extensions are compiled for one GPU architecture only (`sm_120`, the
RTX 50 series) and the judge is compiled for the build machine's exact CPU. The same Dockerfiles
produce images that fail on an RTX 4090.

## The plan

The decision is recorded in [ADR 0010](../decisions/0010-gpu-images-built-once.md).

1. **Build each extension once, as a wheel.** A dedicated build compiles every extension for a
   fixed combination of Python, PyTorch and CUDA, and for three GPU architectures at once (RTX 30,
   40 and 50). The wheels are published with a release. Worker images install them like any other
   package, so a worker build becomes a download.
2. **Separate build and run stages.** Compilers and the CUDA toolkit stay in a build stage. The
   run stage starts from a slim Python image, as the image worker already does.
3. **Cache what is downloaded.** Package and compiler caches are mounted during builds, so a
   change early in a Dockerfile no longer costs a full rebuild.
4. **Share layers.** Workers that can use the same PyTorch version start from a common base, which
   is stored and pulled once.
5. **Publish images.** Each release pushes images to the GitHub Container Registry. In
   [user mode](run-modes.md), nobody compiles anything.
6. **Stay portable.** No build flag may depend on the build machine's CPU or GPU.

Two constraints shape how this is done:

- **CI runners.** Standard GitHub-hosted runners have no GPU and little disk. The plan was a
  maintainer-controlled runner with attested provenance; what exists today is simpler. The
  `Images` workflow builds the worker images on hosted runners, after freeing disk space, only
  for a release tag and never for a pull request, and it attests nothing. No worker image built
  there has been run yet: the first release is the test.
- **Licences.** Some extensions, nvdiffrast among them, are under licences that restrict
  redistribution or commercial use. An image is published only once the licences of everything
  inside it allow it; otherwise that worker stays a local build, with its wheels still prebuilt
  where permitted.

## What will be tracked

Targets are set after the first multi-stage build is measured, not guessed now.

| Measure | Prototype | How it is tracked |
| --- | --- | --- |
| First start in user mode | About 30 minutes of compilation | Time to pull the images for a release |
| Rebuild after a code change | Seconds (code is mounted, not baked) | Must stay that way in developer mode |
| Size of each worker image | 12 to 48 GB | Recorded per release |
| GPU generations covered | RTX 50 only | Smoke test on each supported generation |
