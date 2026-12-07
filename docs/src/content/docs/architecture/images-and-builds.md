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
  there has been run yet: the first release is the test. Its build cache is kept in the registry
  beside each image, under the tag `buildcache`, because the cache of GitHub Actions (10 GB for the
  whole repository) is smaller than one worker image.
- **Licences.** Some extensions, nvdiffrast among them, are under licences that restrict
  redistribution or commercial use. An image is published only once the licences of everything
  inside it allow it; otherwise that worker stays a local build, with its wheels still prebuilt
  where permitted.

## Memory and time of a build from the sources

What a build from the sources still compiles: TRELLIS.2's three extensions (FlexGEMM, CuMesh,
o-voxel) in the shape image, llama.cpp in the judge image, and the application itself. flash-attn
and natten come as the wheels their authors publish: compiling them took 3 h 17 and 1 h 35 on a
hosted runner of the 1.0.1 release.

A compiler process for CUDA code takes memory: up to about 4 GB for TRELLIS.2's extensions, under
1 GB for llama.cpp. Left to themselves, both builds start two more than the machine has
processors, and `docker compose build` builds every image at once: a machine of 16 GB ran out of
memory. `task up:gpu` therefore builds through `scripts/build-images.sh`, which reads the memory
Docker has and chooses how many images build at once and how many files each compiles at once
(the table is in [Installing](../guide/installing.md)). The release workflow uses the profile of a
machine of 8 GB (one file at a time for the shape image, four for the judge) on hosted runners of
16 GB and four cores, so that a published image never depends on how close its build came to
running out of memory.

Measured cold (empty cache) in a build container capped at the memory below, with no swap and four
processors, like a hosted runner; peak is the memory the compilers held, the time leaves out writing
the image:

| Image, what it compiles | 8 GB | 16 GB |
| --- | --- | --- |
| shape: TRELLIS.2's three extensions | 1 file at once: 20 min, peak 3.9 GB | 2 at once: 12 min, peak 6.2 GB |
| judge: llama.cpp | 4 at once: 29 min, peak 1.8 GB | 8 at once: 30 min, peak 2.8 GB |
| rig: nothing (flash-attn comes as a wheel) | 3 min, peak 0.2 GB | |
| application: the control plane and the interface | 1 min, peak 0.9 GB | |

No build ran out of memory. With four processors, eight files at once do not make llama.cpp
faster; they do on a machine with more. One file at a time, llama.cpp had compiled 160 of its 336
files after an hour: that is why the judge compiles one file per 2 GB and not per 8.

## A change of code rebuilds a small layer

The image, shape, judge and assembly images install their locked environment in a stage of its
own, `deps`, which reads only the worker's `pyproject.toml` and `uv.lock` (and, for shape, the
compiled extensions). The worker and the SDK are built as two wheels in a stage `ours` and
installed on top, in a layer of their own. A change of Python code therefore neither installs the
environment again nor rewrites its layer, and a user who pulls a new release downloads only the
layers that changed. Measured on the reference machine, with the cache warm, after adding one line
to a file of the SDK:

| Image | Before: rebuild, new layer | After: rebuild, new layer |
| --- | --- | --- |
| image | 178 s, 7.3 GB | 13 s, 287 kB |
| shape | 200 s, 8.2 GB | 6 s, 496 kB |
| judge | 7 s, 46 MB | 4 s, 254 kB |
| assembly | 10 s, 194 MB | 14 s, 373 kB |

## What will be tracked

Targets are set after the first multi-stage build is measured, not guessed now.

| Measure | Prototype | How it is tracked |
| --- | --- | --- |
| First start in user mode | About 30 minutes of compilation | Time to pull the images for a release |
| Rebuild after a code change | Seconds (code is mounted, not baked) | Must stay that way in developer mode |
| Size of each worker image | 12 to 48 GB | Recorded per release |
| GPU generations covered | RTX 50 only | Smoke test on each supported generation |
