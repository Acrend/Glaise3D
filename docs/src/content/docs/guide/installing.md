---
title: Installing
description: What you need, how to start the demo or the real workers, every setting of the .env file, what the first start downloads and how to stop or erase everything.
sidebar:
  order: 2
---

Glaise3D runs in Docker or, on Linux, from an archive or a desktop AppImage without Docker. There
are two ways to start it: the **demo**, which needs no GPU and shows the whole interface with
simulated results, and the **real workers**, which need an NVIDIA GPU and download models. Both
serve the application on <http://localhost:7900>.

> [!IMPORTANT]
> Each release publishes its images on the GitHub Container Registry, and the one-command install
> (`docker compose up` with a downloaded `compose.yaml`) pulls them. That path is new and little
> tested. Building from the sources, described beside it below, always works.

## What you need

- **Docker with Compose 2.24.4 or newer** (`docker compose version` prints it). The overlays use
  the `!reset` and `!override` tags of the compose files, which older versions refuse, and
  `task down` reads them even for the demo. Nothing else is installed on the machine: every tool
  runs in a container.
- **For the real workers:** an NVIDIA GPU, its driver and the NVIDIA Container Toolkit on the
  host. The GPUs aimed at, and how much memory each stage needs, are on the
  [hardware page](hardware.md); the numbers are not repeated here. To check that Docker sees
  the GPU: `docker run --rm --gpus all ubuntu nvidia-smi` must print the card (the toolkit puts
  `nvidia-smi` in the container). Installing the toolkit is described in
  [NVIDIA's guide](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).
- **Optional:** [Task](https://taskfile.dev) (the binary is called `go-task` on some Linux
  distributions) for the short commands used when building from the sources.

## The demo, without a GPU

The demo is the real control plane and the real interface with simulated workers. The pictures
and 3D models are placeholders. It is the quickest way to see how the studio works.

From the released images, one file is enough:

```sh
curl -O https://raw.githubusercontent.com/Acrend/Glaise3D/main/compose.yaml
docker compose up
```

From the sources:

```sh
git clone https://github.com/Acrend/Glaise3D.git
cd Glaise3D
docker compose -f compose.yaml -f compose.build.yaml up --build
```

With Task, `task up` does the same, and `task up:release` starts the released images instead of
building. The first build takes a few minutes. Then open <http://localhost:7900>.

### The demo without Docker, on Linux

Each release also carries the demo as an archive for Linux on `x86_64` and on `aarch64` (ARM):
the control plane, the interface and the simulated workers, as static binaries that run on any
distribution. Nothing else is needed, not even Docker.

```sh
# Pick the archive of your architecture (uname -m) on the releases page, then:
sha256sum -c glaise3d-X.Y.Z-linux-x86_64.tar.gz.sha256
tar -xzf glaise3d-X.Y.Z-linux-x86_64.tar.gz
glaise3d-X.Y.Z-linux-x86_64/glaise-demo
```

Then open <http://127.0.0.1:7900>; Ctrl-C stops it. Its library is kept in
`~/.local/share/glaise3d-demo`, apart from the real one. `glaise-demo` reads `GLAISE_LISTEN`,
`GLAISE_DATA_DIR` and `GLAISE_MOCK_SPEED`. The control plane starts the six simulated workers
itself, starts one again when it stops, and keeps the log of each in the `logs` folder of that
library. From the sources, `task package:linux` builds the archive into `data/dist/` and
`task test:archive` tries it.

The archive also starts the real workers, without Docker, on an NVIDIA card with driver 570 or
newer, a C compiler (gcc) and the OpenGL libraries of a desktop:
`glaise3d-X.Y.Z-linux-x86_64/glaise-studio`. Its library is `~/.local/share/glaise3d`. No worker
runs at first: each needs its engine (Python, PyTorch, the CUDA libraries, several gigabytes),
installed once from the **Engines** section of the Models window, which then starts it; the models
are downloaded from the same window, as with the containers. The engines of the 3D model, rig and
animation workers also need parts that each release publishes for its version, from 1.2.0 on; a
build from the sources has no release and takes them from a folder given in
`GLAISE_ENGINE_PARTS`.

### The demo in a window of its own, on Linux

The desktop application is the same archive in a window: no browser to open, no terminal, and
closing the window stops everything. On a machine with an NVIDIA driver it starts the real
workers, as `glaise-studio` does, with the library `~/.local/share/glaise3d`; elsewhere it starts
the demo. `--demo` (or `GLAISE_DESKTOP_LAUNCH=demo`) asks for the demo on any machine. It is one
file, an AppImage for `x86_64`, which holds the window and, from the archive above, the control
plane, the simulated worker, the interface, uv and the code of the real workers. Each release
carries it, from the first one after 1.0.1:

```sh
# Download Glaise3D-X.Y.Z-x86_64.AppImage and its .sha256 from the releases page, then:
sha256sum -c Glaise3D-X.Y.Z-x86_64.AppImage.sha256
chmod +x Glaise3D-X.Y.Z-x86_64.AppImage
./Glaise3D-X.Y.Z-x86_64.AppImage
```

A file manager starts it with a double click once it is marked as executable. From the sources,
`task package:linux package:appimage` builds it into `data/dist/`.

- The window shows the interface of the control plane it started itself, on
  `http://127.0.0.1:7900` or, when that port is taken, on the next free one, which it then keeps:
  the interface remembers its settings per address.
- The library is `~/.local/share/glaise3d` with the real workers, and the one of the archive's
  demo, `~/.local/share/glaise3d-demo`, with the demo (`GLAISE_DATA_DIR` chooses another). Its
  `logs` folder holds `window.log`, `glaise.log` and the log of each worker. When the control
  plane cannot start, or stops, the window says so, shows the error the control plane ended on
  when it wrote one (in English), and where these logs are. One library serves one Glaise3D at a
  time: started while the archive's demo runs on the same library, the window says that another
  Glaise3D is already running.
- A link to another site opens in your browser, and a file you export is saved where you say.
- Starting it a second time brings the window that exists forward.
- It needs FUSE 3, which desktop distributions install, and not the older FUSE 2 library. With
  no FUSE at all (in a container), `--appimage-extract-and-run` starts it from a temporary folder.
- On a system that refuses the user namespaces Chromium's sandbox needs, the window starts
  without that sandbox instead of not starting, and writes it in `window.log`. The window only
  ever loads the local interface.
- Without a GPU that Chromium accepts, the 3D viewer says it cannot show 3D. The tests of the
  window make it draw in software by starting the file with
  `--ignore-gpu-blocklist --enable-unsafe-swiftshader`: two switches of Chromium meant for
  tests, not for everyday use.

`task test:appimage` drives the window on a virtual screen, then starts the file on clean Ubuntu
22.04, 24.04 and 26.04, Debian 13 and Fedora 45 systems.

## The real workers, with an NVIDIA GPU

`compose.gpu.yaml` is an overlay: it replaces the simulated workers by the real ones (FLUX.2 klein
4B for pictures, TRELLIS.2 4B for 3D models, Qwen3.5 9B in llama.cpp for reviews, SkinTokens and
UniRig for rigs, UniMate for animations, and the assembly worker, which needs no model and no GPU).
The image worker also offers, from the Models window, FLUX 3 Klein (FLUX Kommunity License,
conditions apply), Qwen-Image 2.1 Turbo (Qwen Research License, forbidden for commercial use, so the
interface asks for consent) and lighter versions of them. It reserves the GPU for the workers and
gives them a volume for the models.

From the released images, download the overlay beside `compose.yaml`:

```sh
curl -O https://raw.githubusercontent.com/Acrend/Glaise3D/main/compose.yaml
curl -O https://raw.githubusercontent.com/Acrend/Glaise3D/main/compose.gpu.yaml
docker compose -f compose.yaml -f compose.gpu.yaml up
```

From the sources, add the two build overlays:

```sh
docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
  -f compose.gpu.build.yaml up --build
```

`task up:gpu` does the same, and `task up:release:gpu` starts the released images. The first
build from the sources compiles the CUDA extensions of TRELLIS.2, in the 3D worker; the other
native pieces (flash-attn, natten, llama.cpp) come as the builds their authors publish. A compiler
process takes up to about 4 GB of memory, so `task up:gpu` sizes the build to the memory Docker has
(on Docker Desktop, the memory its settings give it):

| Memory | Images | Files compiled at once in the 3D worker |
| --- | --- | --- |
| Under 8 GB | not built: start the released images | |
| 8 GB | one after another | 1 |
| 16 GB | one after another | 2 |
| 32 GB | one after another | 4 |
| 60 GB or more | all at once | one per 8 GB of half the memory |

That is one file per 8 GB, never more than the machine has processors.
`GLAISE_BUILD_MEMORY=8 task up:gpu` builds as if the machine had 8 GB, to leave room for other
programs. The `docker compose` command above builds every image at once, compiling one file at a
time. Measured cold on 8 GB and four processors, TRELLIS.2's extensions take 20 minutes and each
other image a few minutes, plus the downloads and the writing of the images; with 16 GB, the
extensions take 12 minutes. Later builds reuse Docker's cache.

### nvdiffrast, for research and evaluation

The 3D worker draws its textures with a rasteriser of its own. It can also draw them with NVIDIA's
nvdiffrast, the one TRELLIS.2 was written with. **Its licence allows research and evaluation
only**, so the published images never contain it: the Models window lists it under
**Rasteriser**, with its licence, and downloads it (17 MiB) once you accept that licence. It is
usable at once, without restarting anything. A model exported with nvdiffrast, with everything
made from it, is marked as not for commercial use. The reasons are in
[ADR 0039](../decisions/0039-nvdiffrast-may-be-added-by-who-builds-the-worker.md) and
[ADR 0057](../decisions/0057-nvdiffrast-is-downloaded-like-a-model.md).

A worker built from the sources can have it compiled in instead, for a few more minutes of build;
building it is accepting the licence for this machine, and there is then nothing to download:

```sh
GLAISE_NVDIFFRAST=1 task up:gpu
```

On a machine without internet, or to use a copy of the wheel, put the file in the models folder
and give its path inside the container and its SHA-256 with `GLAISE_NVDIFFRAST_URL` and
`GLAISE_NVDIFFRAST_SHA256`; `task build:nvdiffrast-wheel` builds the wheel from the sources.

If a worker cannot start because the GPU is not available to Docker, see
[Troubleshooting](troubleshooting.md).

### The four compose files

| File | What it holds |
| --- | --- |
| `compose.yaml` | The demo: the application image, pulled, and the simulated workers |
| `compose.gpu.yaml` | Overlay: the real workers, pulled, with the GPU, the models volume and the tmpfs they need |
| `compose.build.yaml` | Overlay: builds the application image, named `glaise3d:local` |
| `compose.gpu.build.yaml` | Overlay: builds the six worker images, named `glaise3d-worker-<name>:local` |

A local build never takes the place of a released image in the local cache. The reasons for this
layout are in [Run modes](../architecture/run-modes.md).

## Settings: the `.env` file

Settings are read from the environment or from a file named `.env` beside `compose.yaml`. Each
one is optional.

| Setting | Default | What it does |
| --- | --- | --- |
| `GLAISE_VERSION` | `latest` | The release of the images to run, for the application and the workers. `latest` follows the plain releases only: a pre-release must be named, for example `1.0.0-rc.1` |
| `GLAISE_REGISTRY` | `ghcr.io/acrend` | Where the images come from (for a mirror, for example) |
| `GLAISE_PORT` | `7900` | The port of this machine the application is published on |
| `GLAISE_BIND` | `127.0.0.1` | The address it is published on: this machine only by default. See [Remote access](remote-access.md) |
| `GLAISE_ACCESS_TOKEN` | none | The token asked from another machine, 16 characters at least. Required when `GLAISE_BIND` is not a loopback address |
| `GLAISE_ALLOWED_HOSTS` | none | Other names of this machine to open the application under without a token, comma-separated. `localhost` and `127.0.0.1` always work. See [Remote access](remote-access.md) |
| `GLAISE_VRAM_BUDGET_MB` | detected | A budget of video memory, in MiB. Set it with `GLAISE_RAM_BUDGET_MB`, or leave both unset for detection |
| `GLAISE_RAM_BUDGET_MB` | detected | A budget of system memory, in MiB. Same rule |
| `GLAISE_MOCK_SPEED` | `1` | Multiplies the simulated durations. Demo only |
| `GLAISE_PROTOTYPE_LIBRARY` | none | A folder of this machine that holds a library of the prototype (its `items` folder, its data directory or its checkout). The interface then offers to import it. It is mounted read-only |
| `GLAISE_MODELS_DIR` | the `models` volume | Where models are stored: a folder of this machine, which the workers must be able to write (see [A models folder of your own](#a-models-folder-of-your-own)). Real workers only |
| `HF_TOKEN` | none | A Hugging Face token, for the models that ask for an account (see below); it can also be entered in the Models window. Real workers only |
| `GLAISE_DATA_VOLUME` | `glaise3d_data` | The name of the volume that holds the library. Change it to keep a test away from your library |

The memory budget can also be read and changed in the interface; see the memory panel in
[Using the studio](using-the-studio.md).

### The Hugging Face token

TRELLIS.2 reads the picture with DINOv3, which Meta gives only to accounts that accepted its
licence. Accept it on the
[model's page](https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m), create a read
token in your Hugging Face settings, and give it to the application. The simplest way is the
**Hugging Face account** section of the Models window: it lists the models that ask for access,
says what to do in three steps, and keeps the token on this machine, in the data folder of
Glaise, until you remove it. The workers use it at once, with no restart.

The other way is the environment, which is used when nothing is entered in the window:

```sh
HF_TOKEN=hf_... docker compose -f compose.yaml -f compose.gpu.yaml up
```

The same token downloads the two other models that ask for an account, once the account has accepted
their terms: FLUX 3 Klein, on the [Black Forest Labs model
page](https://huggingface.co/black-forest-labs/flux-3-image-klein), and BRIA RMBG-2.0, on the [BRIA
model page](https://huggingface.co/briaai/RMBG-2.0). BiRefNet is the default background remover. To
use the non-commercial RMBG-2.0 weights, download them through the Models window and choose RMBG-2.0
as the cut-out model of a 3D model (`cutout: rmbg-2.0` for `shape.generate`).

## What the first start downloads

Nothing is downloaded by the demo. With the real workers, each model is fetched the first time a
job needs it, into the `models` volume; later starts reuse it.

| First use of | Download | Model | Licence | Commercial use |
| --- | --- | --- | --- | --- |
| A picture | about 16 GB | FLUX.2 klein 4B (the default) | Apache-2.0 | allowed |
| A 3D model | about 16 GB | TRELLIS.2 4B | MIT, with DINOv3 under the DINOv3 License | conditions apply |
| A review | about 10 GB | Qwen3.5 9B (8-bit) | Apache-2.0 | allowed |
| A rig (default) | 1.6 GB | SkinTokens | MIT | allowed |
| A rig with UniRig | 5.8 GB | UniRig | MIT | allowed |
| An animation | about 2 GB | UniMate | CC BY-NC 4.0 | forbidden |

That makes about 44 GB for the whole chain with SkinTokens. The rig sizes are for the files the
worker fetches.

The judge also offers Gemma 4 12B (about 13 GB to download) and Qwen3.8 27B (about 21 GB). Both
weights use Apache-2.0. Select them where a review is asked, or manage their files in the Models
window. The first use of a cache copied from the prototype needs access to Hugging Face to verify
the files and record that the cache is complete. Matching files are reused.

**UniMate forbids commercial use**, and so does what it makes. It is therefore never downloaded
on its own: the interface asks for your agreement first, on a screen titled "The animation model
must be downloaded first", with the button "Download and animate". What a result may be used
for is shown on its identity card, computed from the licences of every model that took part.

The Models window of the interface (the download icon at the top right) lists every model with
its licence, its size on disk, whether its files are there and whether it fits the memory
budget. It downloads a model and deletes its files.

## Where things live

| What | Where |
| --- | --- |
| The library: the database and the files of every job | The Docker volume `glaise3d_data` (the name of `GLAISE_DATA_VOLUME`) |
| The downloaded models | The `models` volume of the project, or the folder of `GLAISE_MODELS_DIR` if set |

With the default project name, Docker Compose names the models volume `glaise3d_models`. To move
or back up the library, see [Upgrading](upgrading.md).

### A models folder of your own

The workers run as the user `glaise`, uid 10001, not as you. A folder named by
`GLAISE_MODELS_DIR` must therefore belong to that user, or downloads fail with a permission
error. Create it before the first start: a folder that does not exist is created by Docker and
belongs to root.

```sh
sudo mkdir -p /srv/glaise3d-models
sudo chown -R 10001:10001 /srv/glaise3d-models
```

On a system with SELinux in enforcing mode (Fedora, for example), the containers cannot even read
the folder until it is labelled for them:

```sh
sudo chcon -Rt container_file_t /srv/glaise3d-models
```

The `models` volume, used when `GLAISE_MODELS_DIR` is unset, needs neither step.

## Stopping and erasing

- **Stop:** `docker compose down`, or `task down`, which stops either variant. The library and
  the models are kept.
- **Look at the logs:** `docker compose logs`, or `task logs` to follow them.
- **Erase the library:** stop the application, then remove the volume that `GLAISE_DATA_VOLUME`
  names, `glaise3d_data` by default: `docker volume rm glaise3d_data`. Check the name first if you
  changed it, so that you do not remove another library.
- **Erase the models:** delete a model from the Models window, or stop the application and remove
  the whole volume with `docker volume rm glaise3d_models`. A folder of `GLAISE_MODELS_DIR` is
  never removed by Docker: delete it yourself.

> [!CAUTION]
> `docker compose down --volumes` removes every volume that the files it is given declare. With
> `compose.yaml` alone that is the library; with `-f compose.gpu.yaml` as well, it is also the
> models volume, about 44 GB to download again. `task down` never removes a volume.

Erasing is final: no copy is kept.

## A prototype library and SELinux

Set `GLAISE_PROTOTYPE_LIBRARY` before starting and the library of the interface offers to import
it. On a system with SELinux in enforcing mode, the container cannot read a folder of your home
as it is. Either label the folder for containers (`chcon -Rt container_file_t`), or start the
control plane with labels turned off for it (`security_opt: ["label=disable"]` in a
`compose.override.yaml`). See [Run modes](../architecture/run-modes.md).
