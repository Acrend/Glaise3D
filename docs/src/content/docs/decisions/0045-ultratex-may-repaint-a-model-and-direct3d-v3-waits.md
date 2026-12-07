---
title: "ADR 0045: UltraTex may repaint a finished model; Direct3D-V3 waits"
description: TRELLIS.2 stays the shape engine and the default chain does not change. UltraTex would be offered after 1.0 as an optional, non-commercial repaint of a finished model's base colour, for cards of 16 GB and more. Direct3D-V3 is not added for now.
sidebar:
  label: "0045 UltraTex and Direct3D-V3"
---

**Status:** Proposed · **Date:** 2026-12-07

## Context

The [roadmap](../guide/roadmap.md) lists two candidates after 1.0. Neither had been measured on
our models:

- **[Direct3D-V3](https://github.com/DreamTechAI/Direct3D-V3)** takes a coarse mesh and the
  source picture and gives back a dense mesh (two million triangles here) without colours. It
  refines in a cascade of up to three stages (512, 1024, 1536), each a model of 1.25 billion
  parameters, conditioned by DINOv3 ViT-H+/16.
- **[UltraTex](https://github.com/yiboz2001/UltraTex)** paints six views of a mesh from the
  source picture: a LoRA and a decoder on FLUX.2 klein base 9B, guided by rendered normals. It
  ships no baker: the caller projects the views onto the UV layout.

A prototype ran both outside the application, on the three subjects of the night bench of
6 December (a knight in plate armour, a witch, a fox), starting from the TRELLIS.2 models of the
owner's library (about 490,000 triangles, 4096 textures; knight and witch made at 1024). Every run
was on an RTX 5090 of 32 GB shared with other processes, under a cap of about 22 GiB, while other
benches loaded the CPU (load average 15 to 90): the CPU stages below are slower than on an idle
machine. The prototype is not in the repository (see "Where the evidence is").

The chain the prototype ran:

1. Direct3D-V3 refines the TRELLIS.2 mesh, at 1024 or 1536 (16 steps, CFG 4.0).
2. The refined mesh is reduced and unfolded with the shape worker's own code (CuMesh, the same
   cleaning, smoothing and chart settings as `glaise_shape.export`) to the two presets:
   `all_round` (500,000 triangles, 4096 textures) and `game` (60,000 triangles, 2048 textures).
3. Either the TRELLIS.2 texture is carried over, texel by texel, from the nearest point of the
   TRELLIS.2 surface; or UltraTex paints six views at 1024 (25 steps, its DiT in fp8) and our
   baker projects them onto the UV layout (visibility by depth, weights by angle, the texels no
   view sees filled from their neighbours). UltraTex was also run on the TRELLIS.2 meshes
   themselves, without Direct3D-V3.

## Options

1. **Keep TRELLIS.2 only.**
2. **Add Direct3D-V3 as a geometry refinement**, keeping the TRELLIS.2 colours, carried over.
3. **Add UltraTex as a texturing stage** on the models the shape worker already makes.
4. **Add both**: Direct3D-V3 for the geometry, UltraTex for a texture painted for that geometry.

## Measurements

**Direct3D-V3**, whole pipeline (DINOv3 and the three stages on the GPU), two million triangles out:

| Subject | Grid | Tokens of the last stage | Seconds | VRAM peak (card) | PyTorch peak |
| --- | --- | --- | --- | --- | --- |
| knight | 1024 | 28,299 | 49 | +10.0 GiB | 9.5 GiB |
| knight | 1536 | 72,079 | 130 | +14.6 GiB | 13.4 GiB |
| witch | 1024 | 15,754 | 31 | +9.0 GiB | 8.8 GiB |
| witch | 1536 | 35,761 | 65 | +12.3 GiB | 10.6 GiB |
| fox | 1536 | 99,186 | 194 | +17.5 GiB | 15.7 GiB |

The peak follows the tokens of the last stage, so it depends on the subject: a fox with a large
tail needs 5 GiB more than a slim witch at the same grid.

**Reduction and UV layout** of the 1536 meshes with the shape worker's code: 481,000 to 493,000
triangles in 29 to 37 s (the reduction itself takes about a second, the layout the rest), 59,000
triangles in 1 to 2 s; +0.4 GiB of VRAM, 1.7 GiB of RAM.

**UltraTex**, views at 1024, its 9B DiT in fp8:

| Mesh | Whole run | of which text encoder (CPU) | LoRA merge and fp8 (CPU) | VRAM peak (card) | PyTorch peak | RAM peak | Bake (CPU) | Texels seen by a view |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| knight, Direct3D-V3 500k | 182 s | not recorded | 38 s | +14.1 GiB | 13.2 GiB | 32.2 GiB | 16 s | 56 % |
| witch, Direct3D-V3 500k | 224 s | 82 s | 64 s | +14.2 GiB | 13.2 GiB | 32.1 GiB | 35 s | 94 % |
| fox, Direct3D-V3 500k | 249 s | 115 s | 42 s | +15.0 GiB | 14.1 GiB | 32.2 GiB | 17 s | 89 % |
| knight, TRELLIS.2 | 148 s | 43 s | 31 s | +14.1 GiB | 13.2 GiB | 32.3 GiB | 15 s | 39 % |
| witch, TRELLIS.2 | 136 s | 40 s | 29 s | +14.2 GiB | 13.2 GiB | 32.0 GiB | 15 s | 49 % |
| fox, TRELLIS.2 (DiT moved to the GPU in bf16, then fp8) | 125 s | – | – | +19.8 GiB | 19.2 GiB | – | 13 s | 46 % |

The sampling itself takes 65 to 95 s; the rest is CPU work that a worker would do once per
loaded model (text encoder, merge) or remove (see below). Moving the DiT to the GPU only after
the LoRA is merged and the weights are in fp8 lowered the peak from 19.8 to 14.1 GiB. Its fp8
weights alone are 8.5 GiB. The same views bake onto the `game` mesh in 7 s.

"Texels seen" counts every texel of the layout, inner walls included. On the knight's Direct3D-V3
mesh, 71 % of the texels are outer surface (visible from some direction) and the six views see
78 % of that; the rest is filled from neighbours, which is where seams show (under the arms,
between the legs, the back of the fox's head).

**What the contact sheets show** (four sides, clay and a close-up of the head, one row per
option):

- **Direct3D-V3 geometry** keeps the silhouette and smooths the surface. The knight's face and
  hair are crisper in clay; small hard details go (the rivets of the knight's chest plate and
  skirt), and so do the fur tufts of the fox. Not a clear win on any of the three.
- **TRELLIS.2 colours carried onto Direct3D-V3 geometry are worse than TRELLIS.2 alone.** Where
  the surface moved, the colours land on the wrong feature: the witch's hair colour spreads in
  patches over her face and chest, the knight's eyes smear across his new face. Option 2 does not
  work without a new texture.
- **UltraTex paints cleanly from every side**, for the geometry it is given: faces drawn on the
  face, rivets painted back on the knight, the flames of the witch's boots, the black tips of the
  fox's ears, backs and sides as sharp as fronts. On TRELLIS.2 meshes the result is about as good
  as on Direct3D-V3 meshes. Its limits: it paints a base colour only (the armour loses the metal
  look that TRELLIS.2's maps give it), the tone is darker, and a few seams show where no view
  looks.
- The `game` preset with the UltraTex views cannot be told apart from `all_round` at full-body
  distance.

**Disk** (decimal GB): Direct3D-V3 15.0 GB, plus DINOv3 ViT-H+/16 3.4 GB (TRELLIS.2 uses the
smaller ViT-L, which cannot stand in): 18.4 GB. UltraTex: FLUX.2 klein base 9B 18.2 GB, the
autoencoder 0.3 GB, the LoRA and decoder 0.6 GB, and Qwen3-8B 16.4 GB, which UltraTex uses only to
encode an empty prompt: 35.5 GB.

**VRAM floor and the 8 GB card workflow** ([ADR 0035](0035-int8-convrot-weights-without-comfyui.md)):
neither model fits 8 GB. Direct3D-V3 needs 9 to 10 GiB at 1024 with its stages kept on the GPU, 12
to 18 GiB at 1536. UltraTex's fp8 DiT alone is 8.5 GiB and the run peaks at 14 to 15 GiB. A 16 GB
card would run UltraTex, and Direct3D-V3 at 1024, one after the other; this was not measured on a
16 GB card.

## Licences

| Part | Licence | Gated on Hugging Face | Commercial use |
| --- | --- | --- | --- |
| Direct3D-V3 code (DreamTechAI) and weights (`wushuang98/Direct3D-V3`) | MIT | no | yes |
| DINOv3 ViT-H+/16 (`facebook/dinov3-vith16plus-pretrain-lvd1689m`), needed by every Direct3D-V3 run | DINOv3 License | yes, manual approval | yes, royalty-free; "Built with DINOv3" must be displayed, the licence passed on, no military or ITAR use |
| flash-attn, built for Direct3D-V3 | BSD-3-Clause | – | yes |
| UltraTex code | MIT (its sparse attention: Apache-2.0) | – | yes |
| UltraTex LoRA and decoder (ModelScope `Yibo-Zhang/UltraTex`) | tagged MIT | no | only as far as the base model allows: they do nothing without it |
| FLUX.2 klein base 9B (`black-forest-labs/FLUX.2-klein-base-9B`, and its fp8 and nvfp4 versions) | FLUX Non-Commercial License | yes, automatic | **no** |
| FLUX.2 autoencoder (`ae.safetensors` of `FLUX.2-dev`, as upstream loads it) | FLUX Non-Commercial License | yes, automatic | no from that repository; the FLUX.2 autoencoder is also published in `FLUX.2-klein-4B` under Apache-2.0 (not checked to be the same file) |
| Qwen3-8B (UltraTex's text encoder) | Apache-2.0 | no | yes |
| The prototype's reduction (CuMesh, MIT), colour transfer, renderer and baker (NumPy, SciPy, moderngl) | MIT and BSD | – | yes; no nvdiffrast ([ADR 0017](0017-shape-worker-of-free-software.md)) |

UltraTex's LoRA was trained on FLUX.2 klein base 9B, so the base cannot be swapped for the
Apache-2.0 klein 4B. **UltraTex is therefore non-commercial**, like UniMate
([ADR 0021](0021-rig-and-animation-workers.md)). Direct3D-V3 alone is usable commercially, with
DINOv3's attribution and a manual access request.

## Decision proposed

1. **TRELLIS.2 stays the shape engine, and the default chain does not change.** Nothing here is
   for 1.0.
2. **Direct3D-V3 is not added for now** (options 2 and 4). Its geometry is not better on our
   subjects, it needs a new texture to be of any use, and it costs one to three minutes, 9 to
   18 GiB of VRAM, 18.4 GB of disk and a manual access request. It can be measured again when a subject
   class shows a gain (close-up faces, for example), or when a newer version comes out.
3. **UltraTex may be offered after 1.0 as an optional repaint of a finished model** (option 3):
   a task of its own, on a model the shape worker made (TRELLIS.2 or Pixal3D), that keeps the
   model's mesh, UV layout, metal-roughness and normal maps and replaces its base colour with the
   baked views. Offered as UniMate is: downloaded only when the user accepts the FLUX
   Non-Commercial License, and the result marked non-commercial in the licence of the creation.
   It would declare about 15 GiB of VRAM, so it is not part of the 8 GB card workflow.

This record becomes Accepted once the owner has looked at the contact sheets and agreed. The
worker itself is then a separate change, with its own pull request.

## Consequences

- No change to the code, the images or the downloads now.
- A repaint worker would carry a second Python environment (torch 2.8 and Triton 3.4 for the
  sparse attention on Blackwell; upstream pins versions that do not support that card), the
  baker (CPU) and the renderer of the normal views, and would run as the rig and animation
  workers do, with the upstream code in a child process.
- Its download shrinks from 35.5 to 19.1 GB if the embedding of the empty prompt (a 12 MB tensor)
  is shipped instead of Qwen3-8B (16.4 GB): UltraTex's prompt is always empty for this use. Whether
  that tensor can be distributed under Apache-2.0 is to be checked with the rest.
- It needs about 32 GiB of RAM as prototyped (Qwen3-8B and the DiT on the CPU together); without
  Qwen3-8B, and with the DiT read directly in fp8, about half is expected (not measured).
- Measures to take before the worker: a 16 GB card; the seams and the darker tone against
  TRELLIS.2's own texture on more subjects; whether the four samples UltraTex can draw (one was
  drawn here) are worth their time.

## Where the evidence is

On the reference machine, not in the repository (outputs under `data/` are never committed):

- `data/dev/proto-d3dv3/`: the prototype (Dockerfiles, runners, `decimate_uv.py`,
  `texture_transfer.py`, `bake_views.py`, `compare_sheet.py`, `run_game.sh`) and its README.
- `data/dev/out/d3dv3/compare-knight.png`, `compare-witch.png`, `compare-fox.png`: the contact
  sheets, one row per option.
- `data/dev/out/d3dv3/game/` and `data/dev/out/d3dv3/ultratex/`: every mesh, texture and `.json`
  of measures quoted here.
- `data/dev/out/bench/REPORT.md`, section 5: the Direct3D-V3 runs of the night bench.
