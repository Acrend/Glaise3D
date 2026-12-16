---
title: Native packages
description: The plan for installing Glaise3D without Docker after 1.0.0 - Linux first, one small package whose engines are fetched from the interface - and the tracks open for Windows and macOS.
sidebar:
  order: 6
---

> [!NOTE]
> This page is a plan. What is decided is in
> [ADR 0037](../decisions/0037-linux-packages-come-first-and-stay-small.md), which supersedes
> [ADR 0014](../decisions/0014-desktop-packaging-stays-open.md): Linux first, small packages,
> engines and models fetched, never bundled. Step 1 is done: each release carries the Linux
> archives. Step 2 is done: `glaise serve --launch demo` starts the simulated workers, and
> `glaise serve --launch local` the real ones from their engines. Step 3 is done: what an engine
> is, how it is installed and what a release must publish for it is decided in
> [ADR 0063](../decisions/0063-an-engine-is-a-folder-installed-by-uv-from-the-locks-of-the-package.md),
> the engines install from the Models window, and each release since 1.2.0 publishes their
> compiled parts. The window of step 5 exists: `task package:appimage` builds its AppImage, which
> starts the real workers on a machine with an NVIDIA driver and the demo elsewhere.

Version 1.0 runs in containers: one image for the control plane and one per worker, started by
Docker Compose. A native package removes Docker from what a user must install. Linux comes first:
it is the platform the workers already run on, so the work is packaging, not porting. Windows and
macOS are listed below as tracks, each meant to become an issue of its own.

## What already makes this possible

Two lines held since the start ([ADR 0014](../decisions/0014-desktop-packaging-stays-open.md)):

- The control plane is one Rust binary with no Python inside. It builds for any target Rust
  supports, and serves the interface from a folder (`GLAISE_UI_DIR`).
- The control plane reaches the workers only through the [worker protocol](protocol.md), by URL.
  It does not care whether a worker runs in a container, as a process, or on another machine, as
  long as both see the same data directory (files are not sent over HTTP).

What is tied to Linux or to Docker today:

| Piece | Tie | Where |
| --- | --- | --- |
| RAM detection of the control plane | reads `/proc/meminfo` on Linux; elsewhere asks the system through the `sysinfo` crate | `crates/glaise-server/src/memory.rs` |
| RAM measure of a worker | reads `/proc/self/status` | `workers/sdk/src/glaise_worker/memory.py` |
| Starting and stopping the real workers | done by Docker Compose in containers; without Docker, by the control plane from the engines (`--launch local`) | `compose.gpu.yaml`, `crates/glaise-server/src/launcher.rs` |
| Compiled extensions (the TRELLIS.2 extensions) | built inside the worker images, for CUDA 12.8 and RTX 30, 40 and 50; flash-attn, natten and llama.cpp come as the Linux builds their authors publish | `docker/workers/` |
| Blender as a module (rig, animation) | unpacked inside the images | `docker/workers/blender-as-module.sh` |

## The Linux deliverable: one small package, engines fetched from the interface

A user downloads one file of about 100 MB: an AppImage first, a `.deb` later if users ask. It holds
the control plane, the interface, the simulated workers, the Python code of the real workers with
their `uv.lock`, and [uv](https://docs.astral.sh/uv/). It starts at once, in demo mode.

The rest is fetched from the interface, as models already are. The Models window shows, for each
worker, its **engine** (Python, PyTorch, the CUDA libraries and the compiled parts) with its size,
and installs or deletes it with a progress bar. Asking for a model whose worker has no engine
installs the engine first. The only thing the user installs alone is the NVIDIA driver; the
application checks its version at start and says plainly when it is too old.

Why the engines and the models are not inside the package:

| Part | Size | Comes from | Changes |
| --- | --- | --- | --- |
| Glaise3D itself (control plane, interface, worker code) | about 100 MB | this repository | every release |
| Engines (PyTorch, CUDA libraries, compiled parts, Blender) | about 75 GB for the six workers today | PyPI, PyTorch's index, the release | rarely |
| Models (the weights) | about 44 GB, depending on what is chosen | Hugging Face, from their authors | when the user picks another model |

- A GitHub release refuses files above 2 GiB, and the engines alone are tens of GB.
- Most of an engine is not ours. In the image worker, the NVIDIA libraries take 4.2 GB, PyTorch
  1.6 GB and Triton 0.6 GB; the worker's own code takes a few MB. The rig worker holds two whole
  environments of about 10 GB each (SkinTokens and UniRig need different PyTorch versions). These
  libraries are already compiled: they are large because they carry kernels for every operation,
  number type and GPU generation.
- Models are published by their authors under their own licences; some ask for a Hugging Face
  token, and UniMate is downloaded only when the user agrees to its terms. Nobody wants every
  variant of every task.
- A fix of two lines must not download 100 GB again.

Where an engine comes from: PyTorch and the CUDA libraries from PyPI and PyTorch's index, pinned by
each worker's `uv.lock`; the parts the images compile today (the flash-attn and TRELLIS.2 wheels for
CUDA 12.8 and RTX 30, 40 and 50, a llama.cpp server) and Blender as a module from the GitHub release,
each under 2 GiB. Compiling CUDA code needs the toolkit, not a GPU, so CI can build them.

## Linux, in steps

Each step can be released on its own and leaves the Docker path untouched.

### Step 1: the control plane as an archive

The release workflow also builds `glaise` and `glaise-mock-worker` for `x86_64` and `aarch64`
Linux, with the interface beside them, and attaches one archive per architecture to the GitHub
release, with its checksum.

- Outcome: the demo runs from an archive, with no Docker (`glaise serve` and six simulated
  workers).
- Work: a build job per architecture, a static or old-glibc target so that one binary runs on
  every current distribution, a small script or `glaise demo` command that starts the simulated
  workers.
- Real workers: still the released images, reached by URL.

### Step 2: the control plane starts its workers

A second implementation of the worker launcher of ADR 0014, beside Docker Compose: `glaise`
starts each worker as a child process, restarts it when it dies, stops it with the application,
and keeps its log.

- Outcome: one command starts everything, once the engines exist.
- Work: a launcher in `glaise-server` (which worker, which command, which port), a pure rule in
  `glaise-core` for restarts.
- Done: the launcher and its first profile, the demo. `glaise serve --launch demo` starts the six
  simulated workers, and the archive of step 1 runs that one command
  ([Who starts the workers](run-modes.md#who-starts-the-workers)). On Linux a worker never
  outlives a control plane that was killed.
- Done with step 3: the profile of the real workers (`--launch local`), which reads from each
  engine the command of its worker. The processes a real worker starts itself (llama.cpp's
  server, the rig and animation tools) end with their worker through a keeper process of the SDK.

### Step 3: engines installed from the interface

Each worker's engine is installed with uv into the user's data folder
(`~/.local/share/glaise3d/engines/<name>` by default). uv also downloads the Python version the
worker needs.

- Done in 1.2.0: the release publishes the compiled parts as files (`task package:engine-parts`,
  a job of the release workflow). Blender as a module is a wheel of Blender's own index, in the
  locks already.
- Done: the installer (`glaise_engines`, [ADR 0063](../decisions/0063-an-engine-is-a-folder-installed-by-uv-from-the-locks-of-the-package.md)),
  the profile that starts the workers from their engines, and the engines in the interface: an
  engine state per worker in the public API (absent, installing with its step, installed, out of
  date, failed), the installation run by the control plane, which starts the worker when it ends,
  the engine lines of the Models window, and a button to install the missing engine where a
  stage has no worker. Measured on the maintainer's machine,
  with an empty cache and a fast connection: the six engines install in about two minutes and take
  about 25 GB together, against about 75 GB for the six images, because uv stores a package that
  several engines use once.
- Outcome: the real workers run with no Docker, on a machine that has the NVIDIA driver, a C
  compiler for Triton and the OpenGL libraries of a desktop.

### Step 4: smaller engines

uv keeps one cache and links environments to it with hard links: a package of exactly the same
version is stored once on disk, however many engines use it. So the more workers share one version
of Python, PyTorch and the CUDA libraries, the less is downloaded and stored.

- Align the workers on one Python and one PyTorch where their models allow it. The rig is the hard
  case: the flash-attn wheel is built for the PyTorch SkinTokens runs.
- Leave out what no worker uses, such as NCCL (383 MB), which only serves several GPUs working
  together, after checking that nothing loads it.
- Expected: from about 75 GB to perhaps 15 to 20 GB, to be measured.

Two heavier ways are left for later: rebuilding PyTorch for RTX 30, 40 and 50 only (hours of build
for every PyTorch version), and moving models to a light C++ runtime as the judge does with
llama.cpp (none exists for the 3D, rig and animation models).

### Step 5: the package

Steps 1 to 4 put into the file a desktop user expects:

- an AppImage first: one file, every distribution, nothing to host. A `.deb` (and a `.rpm`) later if
  users ask; it brings a clean systemd unit, but each covers one family and updates need an APT
  repository. Flatpak isolates the GPU driver in a way that fights CUDA;
- a `.desktop` entry and an icon that start the application in a window of its own;
- a systemd user unit, for those who want it running in the background.

A desktop window around the interface is decided in
[ADR 0058](../decisions/0058-the-desktop-application-is-a-window-around-the-interface.md): a thin
Electron shell that starts the control plane as a separate process, in an AppImage on Linux and an
installer on Windows. The AppImage above carries that window, weighs more than the 100 MB given on
this page, and may ship in demo mode before steps 3 and 4.

Where the window stands: it is built for Linux (`desktop/`, `task package:appimage`). Since step 3
the archive carries the code of the real workers and uv, and the window starts the real workers
when the machine has an NVIDIA driver, the demo otherwise or when asked with `--demo`. What
follows was written of the demo window.
The AppImage weighs 117 MiB and holds three things of the `x86_64` archive (the control plane,
the simulated worker and the built interface), not its launcher script; its window starts
`glaise serve --launch demo`, shows the interface that control plane serves and nothing else, and
stops it when it closes ([installing](../guide/installing.md#the-demo-in-a-window-of-its-own-on-linux)).
It is built and tried on every pull request: its window driven on a virtual screen, and the file
started on clean Ubuntu, Debian and Fedora systems, with FUSE 3 and no FUSE 2 library. What a
container cannot show is still to be checked on a real desktop before a release carries it: the
GPU, Wayland, the file dialogs, and Chromium's sandbox under Ubuntu's restriction of user
namespaces (the checks of ADR 0058). The release workflow attaches the AppImage to each release,
beside the archives; the Windows installer is not built.

### How it is tested

CI has no GPU. Steps 1 and 2 are tested in CI with the simulated workers. Steps 3 to 5 are tested
on a clean distribution in a container (Ubuntu, Debian, Fedora), where the package is installed as
a user would, with the GPU given to the container. That imitates a fresh machine without installing
anything on the maintainer's own.

### What the owner must decide or provide for Linux

- **Accepted:** ADR 0037 supersedes ADR 0014. Step 2 still changes how workers start: Docker
  stops being the only way.
- **Done in 1.2.0: the publication of compiled wheels and binaries** in the release: their
  licences allow it (flash-attn BSD, llama.cpp MIT, Blender GPL as a separate program, as in the
  images), but it makes the release publish more than images.
- **A first start that takes long**: tens of GB of engines, then the models. The interface shows the
  progress of each, but it stays a long wait on a slow connection.
- **A GPU runner**, or not. Without one, steps 3 to 5 are tested by hand before each release, as
  `task test:gpu` is today. A paid GPU runner would test them on every tag.
- **The oldest system supported**: the NVIDIA driver version (570 or newer for CUDA 12.8) and the
  glibc of the oldest distribution.

## Windows: tracks for later issues

| Track | What it gives | Cost | Open question |
| --- | --- | --- | --- |
| **W1. WSL 2 and Docker Desktop, tested and documented** | The full application, today's images | Low: testing and a guide page | `compose.gpu.yaml` through WSL 2 has never run; the paths of a mounted prototype library differ |
| **W2. A native `glaise.exe`** | The control plane and the demo without Docker or WSL | Low: RAM detection through the Windows API instead of `/proc`, the Ctrl-C path, a build job (done, see below); then a package | The real workers stay in WSL 2 or Docker, which must see the same data folder |
| **W3. Native workers** | Everything without WSL | High, worker by worker | PyTorch, bitsandbytes, llama.cpp and Blender as a module exist for Windows; flash-attn and the TRELLIS.2 extensions have no maintained Windows build and would have to be compiled and kept working there |

W1 is the first one to do: it may be enough for most Windows users. W2 is the same work as Linux
step 1. W3 is only worth it if testers say WSL 2 is the obstacle.

Where W2 stands: the control plane (`glaise`) and the simulated workers (`glaise-mock-worker`)
build and pass the tests of the Rust workspace on Windows, in the `windows` job of CI, on every
pull request. On Windows the RAM is read through the `sysinfo` crate, a worker stops on Ctrl-C
(there is no SIGTERM), and the Hugging Face token file gets the access rights its folder hands
down, those of the data folder. `glaise serve --launch demo` starts the simulated workers there as
it does on Linux, in a job object that ends them with the control plane; a test of the `windows`
job checks it. The desktop application is built there too, as an installer for one user
(`task package:windows`, the `installer` job of CI), and the packaged application is started,
closed and killed once in that job. Nothing is released for Windows yet: the installer has run on
no real machine, and it waits for the [list of things to
try](../contributing/trying-the-windows-installer.md) to be gone through.

[ADR 0059](../decisions/0059-on-windows-the-real-workers-run-in-a-wsl-2-distribution-of-their-own.md)
proposes a fourth track, for after Linux step 3, which would become the product in place of W1:
the Linux application itself, run in a WSL 2 distribution that Glaise3D imports and owns, behind
the native window of W2. W1 would stay a guide page.

What the owner would have to provide: a Windows machine with an NVIDIA card to test on, and, for
any `.exe` or installer handed out, a code-signing certificate (or a signing service such as Azure
Trusted Signing); without it SmartScreen warns every user away.

## macOS: tracks for later issues

macOS has no CUDA. Apple GPUs are reached through Metal (PyTorch's MPS backend, MLX, llama.cpp's
Metal backend). So a Mac cannot run today's workers as they are.

| Track | What it gives | Cost | Open question |
| --- | --- | --- | --- |
| **M1. The Mac as a client of a GPU machine** | The full application on a Mac, run by a Linux machine with the GPU | Very low: it already works with the access token ([ADR 0027](../decisions/0027-one-token-opens-the-application-to-another-machine.md)); a guide page | None technical |
| **M2. A native demo** | The control plane and the simulated workers, for trying the interface | Low: the same as Linux step 1, for `aarch64-apple-darwin` | Is a demo worth a signed package? |
| **M3. Some workers on Metal** | Local work on Apple Silicon | Medium to high, and partial | The judge (llama.cpp has Metal) and the assembly (CPU) should move easily. The image models could run on MPS, without bitsandbytes, so with another way to fit them in memory. TRELLIS.2, Pixal3D and the flash-attn of the rig and animation workers are CUDA kernels with no Metal version: the 3D model would still need a GPU machine |
| **M4. Mixed: Metal workers here, CUDA workers there** | M3 completed by a remote GPU machine | High | Files are not sent over the worker protocol: the two machines would need a shared folder, or the protocol a way to move files, which is a protocol change |

M1 is the first one to do. M3 and M4 depend on what the models of the day can do on Metal; they
should be measured before anything is promised.

What the owner would have to provide for anything handed out on a Mac: an Apple Developer account
(99 USD a year) to sign and notarise the application, else Gatekeeper refuses to open it; and a Mac
with Apple Silicon to test on.

## Issues

One issue per step or track, in the order they are meant to be taken:

| Order | Issue | Step or track |
| --- | --- | --- |
| 1 | [#20](https://github.com/Acrend/Glaise3D/issues/20) | Linux step 1: the control plane and the demo as archives (done in #31) |
| 2 | [#21](https://github.com/Acrend/Glaise3D/issues/21) | Windows W1: the GPU path through WSL 2 |
| 3 | [#22](https://github.com/Acrend/Glaise3D/issues/22) | macOS M1: the Mac as a client of a GPU machine |
| 4 | [#23](https://github.com/Acrend/Glaise3D/issues/23) | Linux step 2: the control plane starts its workers (done: `--launch demo` and, with step 3, `--launch local`) |
| 5 | [#24](https://github.com/Acrend/Glaise3D/issues/24) | Linux step 3: engines installed from the interface (done in 1.2.0) |
| 6 | [#25](https://github.com/Acrend/Glaise3D/issues/25) | Linux step 4: smaller engines |
| 7 | [#26](https://github.com/Acrend/Glaise3D/issues/26) | Linux step 5: the AppImage (attached to each release since 1.1.0; it starts the real workers since 1.2.0) |
| 8 | [#27](https://github.com/Acrend/Glaise3D/issues/27) | Windows W2 and macOS M2: native control plane and demo (started: built and tested on Windows in CI) |
| 9 | [#28](https://github.com/Acrend/Glaise3D/issues/28) | macOS M3: what runs on Apple Silicon |
| 10 | [#29](https://github.com/Acrend/Glaise3D/issues/29) | Windows W3: what native Windows workers would take |

Step 3 counts an engine's size the way a model's is counted. That accounting was reworked in
[#17](https://github.com/Acrend/Glaise3D/issues/17) before step 3 started.
