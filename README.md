# Glaise3D

[![CI](https://github.com/Acrend/Glaise3D/actions/workflows/ci.yml/badge.svg)](https://github.com/Acrend/Glaise3D/actions/workflows/ci.yml)
[![Documentation](https://img.shields.io/badge/docs-acrend.github.io%2FGlaise3D-e0703a)](https://acrend.github.io/Glaise3D/)
[![Licence: Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue)](LICENSE)

Glaise3D is a local-first studio that turns a prompt or a picture into a textured 3D model, then
rigs and animates it, on your own NVIDIA GPU. Nothing leaves your machine.

[Lire en français](README.fr.md) · [Documentation](https://acrend.github.io/Glaise3D/) ·
[Roadmap](docs/src/content/docs/guide/roadmap.md)

> [!IMPORTANT]
> Each release publishes its images on the GitHub Container Registry, a Linux archive and a
> desktop AppImage that run the real workers without Docker
> ([installing](docs/src/content/docs/guide/installing.md)). Installing from them is new and
> little tested; building from the sources, as below, always works.

## What it does

- Turns a prompt into a picture, or takes your own picture.
- Turns the picture into a textured 3D model, shown in a viewer.
- Gives the model a skeleton and skin weights, then makes clips from a sentence.
- Reviews a picture or a 3D model with a local vision model.
- Edits a picture, draws a character, splits it into pieces and assembles them again.
- Lets you choose the model of each role, with lighter versions and ready-made workflows.
- Detects the memory budget of the machine and loads, parks and deletes models for you.
- Runs fully without a GPU in demo mode, with simulated workers.

## Requirements

- Docker with Compose 2.24.4 or newer, and [Task](https://taskfile.dev/installation/) (`go-task`
  on some Linux distributions).
- For the real workers: an NVIDIA GPU and its container runtime.
- About 44 GB of first downloads for the default chain.

## Quick start

```sh
git clone https://github.com/Acrend/Glaise3D.git
cd Glaise3D
task up       # the demo, with simulated workers
task up:gpu   # the real workers (first build: about half an hour, 8 GB of memory or more)
```

Then open <http://localhost:7900>. `task` lists every other task.

## Models and licences

The code is released under the Apache License 2.0. Each model keeps its own licence, which the
interface shows. UniMate and RMBG-2.0 forbid commercial use: they are downloaded only on request.
Some models need a Hugging Face token, which you enter in the Models window.

## Documentation

- [What is Glaise3D?](docs/src/content/docs/guide/what-is-glaise3d.md)
- [Installing](docs/src/content/docs/guide/installing.md) and
  [using the studio](docs/src/content/docs/guide/using-the-studio.md)
- [Hardware](docs/src/content/docs/guide/hardware.md) and
  [troubleshooting](docs/src/content/docs/guide/troubleshooting.md)
- [Architecture overview](docs/src/content/docs/architecture/overview.md)
- [Decision records](docs/src/content/docs/decisions/index.md)

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. Humans and coding agents
follow the rules in [AGENTS.md](AGENTS.md). Report security problems as described in
[SECURITY.md](SECURITY.md). The code is under the [Apache License 2.0](LICENSE).
