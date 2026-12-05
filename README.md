# Glaise3D

[![CI](https://github.com/Acrend/Glaise3D/actions/workflows/ci.yml/badge.svg)](https://github.com/Acrend/Glaise3D/actions/workflows/ci.yml)
[![Documentation](https://img.shields.io/badge/docs-acrend.github.io%2FGlaise3D-e0703a)](https://acrend.github.io/Glaise3D/)
[![Licence: Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue)](LICENSE)

**From a sentence or a picture to a textured, rigged and animated 3D model, on your own GPU.**

Glaise3D is a local-first AI studio. It chains image generation, image-to-3D, export presets,
quality review by local vision models, rigging and animation, and nothing leaves your machine.
*Glaise* is the French word for modelling clay.

[Lire en français](README.fr.md) · [Documentation](https://acrend.github.io/Glaise3D/) ·
[Roadmap](docs/src/content/docs/guide/roadmap.md)

> [!IMPORTANT]
> **Pre-alpha.** A working prototype exists; this repository is its ground-up rewrite. What runs
> today, on an NVIDIA GPU, is the first real path through the new control plane and interface: a
> prompt becomes an image (FLUX.2 klein 4B, Apache-2.0) and the image a textured 3D model
> (TRELLIS.2, MIT), shown in a 3D viewer and kept in a first library; a local vision model
> (Qwen3.5 9B, Apache-2.0) reviews a picture or a 3D model on request, and a 3D model gets a
> skeleton and skin weights (SkinTokens, MIT), then a clip from a sentence (UniMate, CC BY-NC 4.0:
> no commercial use, downloaded only if you agree), saved as GLB and FBX. One request can chain
> all of it, from the prompt to a character with its five usual clips. A picture can be edited, a
> character taken from a photograph, split into pieces and assembled again into one model; the
> memory budget is read from the machine, and a library of the prototype can be imported. Without
> a GPU the whole application runs as a **demo** of simulated workers.

![The prototype's interface in simulation mode: a 3D viewer in the centre, editing tools on the left, versions, identity card and library on the right](docs/src/assets/prototype-model-view.png)

*The prototype's interface, in simulation mode. The rewrite ships in English and French.*

## Try the demo

It needs Docker with Compose v2, and no GPU. One file is enough: it pulls the released image
from the GitHub Container Registry.

```sh
curl -O https://raw.githubusercontent.com/Acrend/Glaise3D/main/compose.yaml
docker compose up
```

This works from the first release candidate on: no image has been published yet. Until then, build
from the sources:

```sh
git clone https://github.com/Acrend/Glaise3D.git
cd Glaise3D
docker compose -f compose.yaml -f compose.build.yaml up --build   # or, with Task: task up
```

Then open <http://localhost:7900>. A build from the sources takes a few minutes the first time.
You get the real job queue, memory planning and interface; the images and 3D models are
placeholders made by simulated workers.

### With an NVIDIA GPU

With the NVIDIA driver and container toolkit installed, add the overlay that swaps the simulated
workers for the real ones. Download `compose.gpu.yaml` next to `compose.yaml` the same way, then:

```sh
docker compose -f compose.yaml -f compose.gpu.yaml up
```

From the sources, add the two build overlays (`task up:gpu` does the same):

```sh
docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
  -f compose.gpu.build.yaml up --build
```

The first build from the sources compiles GPU extensions, which takes about twenty minutes. The
first image and the first 3D model each download about 16 GB of model files into a Docker volume,
the first review about 10 GB and the first rig about 2 GB; later starts reuse them. The animation
model (about 2 GB) is fetched only after you agree to its licence, in the interface.

The 3D model reads the picture with DINOv3, which Meta only gives to accounts that accepted its
licence. Accept it on the
[model's page](https://huggingface.co/facebook/dinov3-vitl16-pretrain-lvd1689m), create a read
token in your Hugging Face settings, and start the application with it:

```sh
HF_TOKEN=hf_... docker compose -f compose.yaml -f compose.gpu.yaml up
```

The token is used for that download and nothing else. On an RTX 5090 a model takes about one
minute on a 1024 grid and two on a 1536 grid, with 9 and 16 GB of VRAM.

## What it does

| Stage | What happens |
| --- | --- |
| Image | A prompt becomes an image, or you bring your own |
| 3D | The image becomes a mesh with PBR textures |
| Export | Cleaning, remeshing, texture baking; presets for general use, games and rigging |
| Quality review | Local vision models grade the result, criterion by criterion |
| Rig and animation | A skeleton is computed, then a sentence becomes an animation clip |
| Pieces and assembly | A character is split into parts, generated separately and reassembled |

Each model and tool has its own licence, and some forbid commercial use. Glaise3D tracks them and
tells you what an export may be used for.

## Where the project stands

The prototype runs the whole chain on one machine with an RTX 5090. The rewrite turns it into a
project other people can run, read and contribute to:

- **Hardware:** NVIDIA RTX 30, 40 and 50 series, with
  [memory tiers](docs/src/content/docs/guide/hardware.md) down to 8 GB of VRAM (bare minimum,
  without guarantee).
- **Two ways to run it:** the developer workflow (Task, Docker Compose, Playwright), and a plain
  `docker compose up` for everyone else.
- **Readable code:** a Rust control plane, Python model workers and a TypeScript interface, with
  typed contracts between them. These choices are
  [proposed and argued](docs/src/content/docs/decisions/index.md), not final.
- **Later:** installable packages for Linux, Windows and macOS.

```mermaid
flowchart LR
  UI["Web UI"] --> API["Control plane<br/>API, job queue, memory manager"]
  API -- "worker protocol" --> W["Model workers<br/>image, 3D, judge, rig"]
  API --> S[("SQLite and files")]
  W --> S
```

| Version | Outcome |
| --- | --- |
| **0.0.1** | Foundations: documentation, decisions, CI/CD, automated releases |
| **0.1.0** | Walking skeleton: gateway, mock workers, new interface shell, no GPU needed |
| **0.2.0 to 0.8.0** | The chain, one stage at a time, then hardware profiles and library import |
| **1.0.0** | Feature parity with the prototype, both run modes documented and tested |

## Documentation

- [What is Glaise3D?](docs/src/content/docs/guide/what-is-glaise3d.md)
- [Architecture overview](docs/src/content/docs/architecture/overview.md) and
  [run modes](docs/src/content/docs/architecture/run-modes.md)
- [Images and build times](docs/src/content/docs/architecture/images-and-builds.md) and
  [performance](docs/src/content/docs/architecture/performance.md)
- [Decision records](docs/src/content/docs/decisions/index.md): the technical choices and why
- [Origins](docs/src/content/docs/history/origins.md): what the prototype built, measured and
  learned

## Working on it

Everything runs in containers. You need Docker with Compose v2 and
[Task](https://taskfile.dev/installation/) (named `go-task` on some Linux distributions).

```sh
task            # list the tasks
task up         # build and start the demo on http://localhost:7900
task up:gpu     # the same with the real models (NVIDIA GPU, about 44 GB download)
task up:release # start the released images instead of building (also: up:release:gpu)
task docs:dev   # documentation site with hot reload
task ci         # everything CI runs: linters, unit and integration tests, browser tests
```

Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. Humans and coding agents
follow the same rules, written once in [AGENTS.md](AGENTS.md). Security reports go through
[SECURITY.md](SECURITY.md).

## Licence

Code and documentation are released under the [Apache License 2.0](LICENSE). The models and tools
that Glaise3D drives keep their own licences.
