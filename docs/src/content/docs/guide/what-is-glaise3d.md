---
title: What is Glaise3D?
description: What Glaise3D does, where the project stands and the principles it keeps from its prototype.
sidebar:
  order: 1
---

Glaise3D turns a text prompt or a reference image into a textured 3D model, then rigs and animates
it. Every step runs on your own computer. *Glaise* is the French word for modelling clay.

![The prototype's interface in simulation mode: a 3D viewer in the centre, editing tools on the left, versions, identity card and library on the right](../../../assets/prototype-model-view.png)

*The prototype's interface, running in simulation mode (no GPU, synthetic model). Its labels are in
French; the rewrite ships in English, French and seven more languages.*

## The chain

| Stage | What happens | Models and tools used by the prototype |
| --- | --- | --- |
| Image | A prompt becomes an image, or you bring your own | FLUX 3 Klein, Qwen-Image 2.1 Turbo, FLUX.2 klein 4B |
| Cut-out | The subject is separated from its background | RMBG-2.0, BiRefNet, ISNet |
| 3D | The image becomes a mesh with PBR textures | TRELLIS.2-4B or Pixal3D |
| Export | Cleaning, remeshing, texture baking, presets for general use, games and rigging | In-house exporter; GLB, OBJ, STL |
| Quality review | Local vision models grade the image and the model, criterion by criterion | llama.cpp with Qwen3.8 27B, Gemma 4 12B, Qwen3.5 9B |
| Rig | A skeleton and skinning weights are computed from the mesh | SkinTokens, UniRig |
| Animation | A sentence becomes a two-second clip on that skeleton | UniMate; GLB and FBX export |
| Pieces and assembly | A character is split into parts generated separately, then put back together | In-house |

The models change quickly. In the rewrite they are described as data (a registry with licence, size
and memory needs), not hard-coded.

## Where the project stands

A prototype exists. It was built on a single machine with an RTX 5090, and its recorded history
spans one week, from 28 November to 4 December 2026. It works, and it taught a lot: the
[origins report](../history/origins.md) records what was built, measured, kept and rejected.

The prototype was also shaped by its speed. This repository is the rewrite that turns it into a
project other people can run, read and contribute to. Its first release, 1.0.0, came out on
6 December 2026; the [releases page](https://github.com/Acrend/Glaise3D/releases) lists the
others.

| | Prototype | Rewrite |
| --- | --- | --- |
| Hardware | Built for one RTX 5090 | NVIDIA RTX 30, 40 and 50 series, with [memory tiers](hardware.md) |
| Code | Python gateway in one 2,365-line file, 2,351-line UI script | Small modules with typed contracts between them |
| Language | French only, down to task names | English code; interface in English, French and seven more languages |
| Running it | The author's Task and Docker workflow | That workflow for developers, plus `docker compose up`, a Linux archive and a desktop AppImage for everyone else |
| Changes | One person, local git | Pull requests, CI, releases cut by a tag |

The plan and its milestones are on the [roadmap](roadmap.md). The reasoning is in the
[architecture overview](../architecture/overview.md) and the
[decision records](../decisions/index.md).

## Principles kept from the prototype

- **Local first.** Nothing leaves the machine. Nothing is installed on it either: everything runs
  in containers or, without Docker, in folders of the user's data directory.
- **A step never replaces its reference unless it wins.** Any refinement (reprojection, remeshing,
  a detailed head) is compared with the model it started from on a fixed benchmark set. If it
  loses, the reference stays.
- **The judge advises, it never discards.** Vision models grade results and point out defects; the
  decision stays with you.
- **Licences are visible.** Some models forbid commercial use. The application says which tools
  produced each file and what that implies.
