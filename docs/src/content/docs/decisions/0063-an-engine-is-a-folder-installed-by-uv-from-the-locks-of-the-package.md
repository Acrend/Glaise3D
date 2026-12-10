---
title: "ADR 0063: An engine is a folder installed by uv from the locks of the package"
description: Without Docker, each worker runs from an engine, a folder of the user's machine that a small Python installer shipped with the workers fills from the uv.lock files of the package, files their authors publish and parts each release publishes; the control plane starts the workers whose engine is installed (`--launch local`) and installs engines from the interface.
sidebar:
  label: "0063 Engines without Docker"
---

**Status:** Accepted · **Date:** 2026-12-10

Carries out step 3 of the [native packages plan](../architecture/native-packages.md), within
[ADR 0037](0037-linux-packages-come-first-and-stay-small.md) (engines and models are fetched,
never bundled) and [ADR 0058](0058-the-desktop-application-is-a-window-around-the-interface.md)
(the window starts the control plane). Nothing changes for the Docker path.

## Context

The owner asked for the AppImage to run the six real workers on the user's NVIDIA GPU, with no
Docker, the models still downloaded by the user. The launcher of the control plane already starts
workers as processes and ties them to its own life (`glaise serve --launch demo`); what is missing
is what the real workers run on.

Each worker image is, read closely, a short list of things on top of `uv sync` of the worker's
lock file:

| Worker | Beyond `uv sync` in its image |
| --- | --- |
| assembly | nothing |
| image | a C compiler, which Triton calls the first time a kernel runs |
| judge | llama.cpp's published `llama-server` build, and the CUDA runtime and cuBLAS of the base image it links against |
| shape | three CUDA extensions compiled for RTX 30, 40 and 50 (FlexGEMM, CuMesh with a patch, o-voxel), MoGe and utils3d built from pinned commits, natten's published wheel, the code of TRELLIS.2, Pixal3D, NAF, UltraTex and MV-Adapter copied as it is, a C compiler for Triton |
| rig | two more locked environments (SkinTokens, UniRig), flash-attn's published wheel in both, the code of both tools with two small patches, the CUDA headers spconv compiles against at run time, the system libraries Blender as a module loads (OpenGL, X11) |
| animation | one more locked environment (UniMate, Python 3.10), UniMate's code, a stand-in for the `blender` program, the same system libraries |

Blender as a module is a wheel of Blender's own package index, already in the locks: nothing to
publish for it. The rest falls in three groups: what uv installs from a lock, files their authors
publish at a fixed address (llama.cpp, natten, flash-attn), and parts that only a build of this
repository makes (the compiled extensions, the patched code, the headers).

### What was measured

On the maintainer's machine (Fedora, RTX 5090, driver 620), into an empty folder with an empty
uv cache, by the installer this record describes, with parts made from the released images:

| Engine | Installed in | On disk, alone |
| --- | --- | --- |
| assembly | 2 s | 0.2 GB |
| judge | 11 s | 1.2 GB |
| image | 24 s | 7.3 GB |
| shape | 17 s | 8.2 GB, most of it the PyTorch the image's engine has too |
| rig | 58 s | 11.5 GB, two environments sharing one PyTorch |
| animation | 14 s | 9.1 GB |
| all six | about 2 min | 25 GB, each package stored once |

The six images take about 75 GB. The difference is uv's cache: an environment is made of hard
links into it, so one version of PyTorch and of the CUDA libraries is stored once however many
engines use it. The times are those of a fast connection; on a slow one the download dominates.

The parts that only this repository builds weigh 66 MB (shape), 4 MB (rig) and 33 MB
(animation), compressed: far below the 2 GiB a release file may hold.

`glaise serve --launch local` started the assembly and judge workers from their engines; a review
asked through the public API ran on the GPU; killing the control plane with `SIGKILL` left neither
the workers nor llama.cpp's server running.

## Decision

1. **An engine is a folder**, `<data>/engines/<worker>` by default (`--engines-dir`). It holds the
   worker's Python environments, the files of its recipe, `launch.json` (how to start the worker)
   and `installed.json`, written last: an engine without it is not installed.
2. **It is installed by `glaise_engines`**, a Python program of the standard library only, shipped
   with the code of the workers (`workers/engines/`), run by uv with a Python uv downloads. Each
   worker has a recipe there, beside its Dockerfile, which it mirrors: a change to one is a change
   to the other.
   - Environments: `uv sync --frozen` of the `uv.lock` files the package ships, with a Python
     version uv manages (never the system's), uv's cache shared by every engine, hard links.
   - **The engine holds no code of this repository.** The SDK and the worker's code are put on
     the path from the package when the worker starts: a new version of Glaise3D reuses the
     engines it finds, and an engine is brought up to date only when a lock file changes.
   - Files their authors publish: downloaded from the address the Dockerfile uses, checked
     against the same SHA-256.
   - Parts: one archive per worker that needs them (shape, rig, animation), `wheels/` and folders
     copied into the engine, with its SHA-256 beside it, from the release of the running version
     or from a folder or address given with `GLAISE_ENGINE_PARTS`.
3. **`glaise serve --launch local`** starts every worker whose engine is installed, as the demo
   profile starts the simulated ones: on a free port of `127.0.0.1`, restarted when it stops,
   stopped with the control plane. `launch.json` names the program, its arguments and its
   variables, with three placeholders the control plane fills at each start: `{engine}`,
   `{workers}` (the code of the package; an AppImage is mounted at a new path each time) and
   `{models}` (`<data>/models` by default, `--models-dir`). The control plane knows nothing else
   of an engine.
4. **A worker's children end with it.** In a container they end with the container; here a killed
   worker would leave llama.cpp's server, or a rig tool and what that started, on the GPU. The SDK
   starts a small keeper process beside the first child: each child runs in a process group of
   its own, given to the keeper, which kills the groups still listed when its pipe from the
   worker closes, however the worker ended.
5. **The state of an engine is part of the public API**: absent, installing (with its step),
   installed, outdated (a lock of the package differs from the one it was installed from) or
   failed (with the reason), and its size on disk. The control plane runs the installer, follows
   its progress, and starts the worker when it ends. The Models window shows one line per engine,
   with its size and a button to install, bring up to date or delete it. A form whose task needs a
   worker without an engine offers to install that engine.
6. **The NVIDIA driver is checked**, from `/proc/driver/nvidia/version`: the engines of the GPU
   workers target CUDA 12.8, which needs driver 570 or newer. An older one is said plainly in the
   interface, and their engines are not offered.
7. **What a release publishes in addition** (owner decision): the three parts archives and their
   checksums, taken from the worker images the same release publishes
   (`docker/engine-parts.Dockerfile`): the compiled packages of the image are packed back into
   wheels, its code folders copied as they are. So an engine runs what the image runs, compiled
   once, and no Dockerfile of a worker changes. Nothing else: PyTorch, the CUDA libraries and
   Blender come from their indexes, llama.cpp, natten and flash-attn from their authors'
   releases.
8. **What the user's machine must have**: the NVIDIA driver (570 or newer); a C compiler (`gcc`)
   for the image and shape workers, which Triton calls; the OpenGL and X11 libraries a desktop
   has, for Blender as a module; GCC's OpenMP runtime (`libgomp.so.1`, installed with `gcc`) and
   OpenSSL 3, which llama.cpp's server loads (missing from bare Ubuntu, Debian and Fedora
   containers: a judge engine installed there starts its worker, whose server then cannot run);
   a glibc at least as recent as PyTorch's wheels require. The interface names what is missing.

## Consequences

- The real workers run without Docker, on a machine with the driver and the few system
  libraries above. The first start downloads about 25 GB of engines before the models.
- Each worker now has two recipes, its Dockerfile and its entry in `glaise_engines`. A test
  checks what can be checked (the projects, the Python versions, the `blender` stand-in); the
  rest is reviewed together.
- The SDK starts one more small process per worker that starts children. It changes nothing in a
  container.
- The judge worker picks a free port for llama.cpp's server at each load instead of 8081: outside
  a container it shares the machine's ports with every other program.
- The rig and animation workers read where their tools are from variables, defaulting to the
  image's paths.
- An engine is not checked file by file after its installation; one that was damaged is deleted
  and installed again from the Models window.
- Each release builds and publishes the parts; a release without them cannot install the shape,
  rig and animation engines (a build of the sources gives them with `GLAISE_ENGINE_PARTS`).

## Alternatives considered

- **Bundle the engines** in the package or the release: refused by ADR 0037 (sizes, 2 GiB limit).
- **Conda or Pixi environments**: one more tool to ship and learn, while every worker already has
  a `uv.lock` that the images install from.
- **Install our packages into the engine** (`uv sync` without `--no-install-project`): every new
  version of Glaise3D would reinstall six engines for a few kilobytes of code.
- **Compile the extensions on the user's machine**: needs the CUDA toolkit (several GB) and hours.
- **One environment for every worker**: their PyTorch versions differ (2.11 and 2.7), and so do
  their Python versions; step 4 of the plan aligns what can be aligned.
- **Kill the children through `PR_SET_PDEATHSIG` alone**: the kernel ties that signal to the thread
  that started the child, and the worker starts its children from job threads that end; nor does
  it reach the children of a child (UniRig's shell scripts start Python).
- **Have the control plane download and unpack in Rust**: it would need TLS, tar and hashing
  crates for what uv and Python's standard library already do, and the recipes would leave the
  workers' side.
