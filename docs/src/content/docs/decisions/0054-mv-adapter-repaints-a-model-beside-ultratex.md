---
title: "ADR 0054: MV-Adapter repaints a model beside UltraTex"
description: The repaint task offers a second model, MV-Adapter on SDXL, whose results may be used commercially within SDXL's licence; it paints the colours only, from six orthographic views the worker draws and bakes itself, under a 14,000 MiB budget.
sidebar:
  label: "0054 MV-Adapter repaint"
---

**Status:** Proposed · **Date:** 2026-12-07

Amends [ADR 0049](0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md): the repaint task
runs with one of two models, chosen per request as [ADR
0029](0029-a-task-runs-with-one-of-several-models.md) allows.

## Context

UltraTex forbids commercial use (FLUX Non-Commercial License). A person who wants to sell what they
make had no way to repaint a model: the card offered UltraTex alone.

[MV-Adapter](https://github.com/huanngzh/MV-Adapter) (Huang et al., ICCV 2025) adds multi-view
attention to Stable Diffusion XL. Its image-and-geometry model (`ig2mv`) paints six orthographic
views of a mesh from the mesh's positions and normals and a reference picture. Its code and adapter
weights are Apache-2.0; SDXL is under the CreativeML Open RAIL++-M License, which allows commercial
use and forbids a list of uses; the half-precision autoencoder it uses is MIT. None of the three
repositories asks for an account.

Upstream's texture pipeline renders with nvdiffrast, which Glaise3D keeps out of its images ([ADR
0017](0017-shape-worker-of-free-software.md)), uses CV-CUDA, doubles each view with
Real-ESRGAN and fills unseen texels with LaMa.

## Decision

- **MV-Adapter is the second model of `shape.repaint`.** UltraTex stays the task's default; the
  repaint card offers a drop-down when the worker offers both. One painter is in memory at a time,
  like any model of the shape worker.
- **The worker draws the six views and bakes them, as it does for UltraTex.** The camera rig belongs
  to the painter: MV-Adapter's is orthographic (half width 0.55 at distance 1.8, the mesh fitted so
  that its largest half side is 0.5), with the front, the two sides, the back, the top and the bottom
  of upstream's `get_orthogonal_camera`. The geometry views and the bake use the worker's own
  rasteriser. Nothing of upstream's texture pipeline is imported: no nvdiffrast, no CV-CUDA, no
  upscaling, no inpainting. Texels no view sees keep their colour, brought to the painting's tone,
  as with UltraTex.
- **Upstream's diffusion code is imported, pinned.** The pipeline, adapter loader, multi-view
  attention and scheduler are copied into the shape image from commit `4277e00`, as UltraTex's code
  is. They need diffusers: 0.39, the newest release that accepts the huggingface_hub of transformers
  4, which the shape worker runs.
- **Colours only.** MV-Adapter paints no metalness or roughness: the worker ignores `materials`
  for it, the model keeps its own metalness and roughness, and the card hides the switch.
- **Fixed prompts, encoded once.** The prompt and the negative prompt are upstream's defaults.
  Their embeddings are computed on the CPU when the model is read, then SDXL's two text encoders
  (1.5 GB) are dropped: they never reach the card.
- **Weights: three pinned repositories, 10.0 GB.** SDXL's half-precision UNet and text encoders,
  the fp16-fix autoencoder and the adapter, downloaded from the Models window like any model. The
  licence is recorded as `conditional`, so the window asks for no consent and the result does not
  carry the non-commercial restriction.
- **Declared memory:** 14,000 MiB of VRAM, 17,000 MiB of RAM during a job, 9,500 MiB parked.

## Measurements

The fox of [ADR 0045](0045-ultratex-may-repaint-a-model-and-direct3d-v3-waits.md) (496,165
triangles, 4096 textures), seed 1, picture not projected, RTX 5090 with PyTorch capped as on a
smaller card:

| VRAM budget | Result | Peak allocated | Time |
| --- | --- | --- | --- |
| None, text encoders on the card | done | 15,598 MiB | 49 s |
| None | done | 14,038 MiB | 49 s |
| 14,000 MiB | done | 13,822 MiB | 48 s |
| 13,500 MiB | out of memory (multi-view attention) | | |

- **Where the time goes:** 18 s to find the picture's camera, 1 s to draw the six views, 22 s to
  paint (50 steps), under 1 s to bake, 4 s to write the file. Reading the model takes 12 s.
- **RAM:** the process peaked at 15.7 GiB; parked, the model holds 8.9 GiB; on the card its
  weights take 6.6 GiB.
- **Quality, by eye:** the six views agree with the picture and with each other (face, scarf, the
  white tip of the tail), the back and the sides are plausible; the bottom view is the weakest.
  Coverage 0.456 and picture fit 0.909, as with UltraTex. Each view is 768 pixels wide: on a 4096
  texture, fine detail is limited by the views.

## Consequences

- A repaint can be used commercially, within SDXL's use restrictions.
- The shape worker depends on diffusers (Apache-2.0), with httpx, httpcore, h11, anyio,
  importlib-metadata, zipp (BSD and MIT) and lazy-importer (Apache-2.0). Moving to a newer diffusers
  waits for transformers 5 in that worker.
- A 16 GB card runs either painter; a 12 GB card runs neither.
- The simulated worker offers both models, so the interface and its tests see the choice.

## Not done

- Upstream's Real-ESRGAN doubling and LaMa inpainting.
- A prompt of the person's own: the prompts are fixed.
- A GPU smoke test through the public API, and a measurement on a real 16 GB card.
