---
title: Parity with the prototype
description: Every feature of the prototype, and whether the rewrite has it, plans it or proposes to leave it out of version 1.0.
sidebar:
  order: 4
---

> [!NOTE]
> Version 1.0.0 is reached when every line below is **done** or **dropped**. The lines marked
> "drop proposed" are proposals: they become decisions when the maintainers confirm them.

The list is the feature inventory of the [origins report](../history/origins.md), line by line.
A version number says in which milestone of the [roadmap](roadmap.md) the line is planned.

## Generation

| Feature of the prototype | In the rewrite |
| --- | --- |
| Text or a brought picture to a 3D model, from one window | Done |
| Several pictures of one prompt; seed | Done |
| Steps and guidance of the picture | Drop proposed: the image model is distilled to four steps and takes no guidance |
| Framing presets (auto, object, character, free) and the warning about held objects | 0.6.0, with characters |
| Editing a picture by an instruction | 0.6.0 |
| Starting again from a picture or from its settings | Done |
| Fineness of the 3D model: 512, 1024 or 1536 | Done |
| Choice of the image model, the cut-out model, the rasteriser and the 3D engine | Drop proposed: one free model per step in 1.0 ([ADR 0017](../decisions/0017-shape-worker-of-free-software.md)); the alternatives of the prototype were not free or did not win their duels |
| A character taken from a photograph (front, back and profile pictures) | 0.6.0 |
| One switch that chains picture, closed mesh, rig and animations | 0.5.0 |
| Queue with progress, cancellation and clearing | Done |

## Library and versions

| Feature of the prototype | In the rewrite |
| --- | --- |
| One entry per picture, with search, filters that add up and a choice of order | Done |
| Grid or list, keyboard navigation, "new" badge | 0.8.0 |
| 3D generations kept with their latent; exporting again without generating | Done |
| Exports kept as versions | Done |
| Identity card of a version and "use these settings" | Done |

## Export

| Feature of the prototype | In the rewrite |
| --- | --- |
| All-round preset (500,000 triangles, 4K) and game preset (60,000, 2K) | Done, without the normal map of the game preset |
| Rig preset (50,000 triangles, openings closed) | Drop proposed: every export is already one closed skin, and the game preset (60,000 triangles) is what a rig wants ([ADR 0021](../decisions/0021-rig-and-animation-workers.md)) |
| The source picture projected onto the texture | 0.6.0: it decided the sharpness of textures in every comparison of the prototype |
| A number of triangles chosen freely; normal map | 0.6.0 |
| Quad retopology | 0.6.0: it needs Blender, which arrives with the rig worker |
| Neural low-poly (LATO.2), relief refinement (Hi3D) | Drop proposed: both were experimental in the prototype |
| Refined or grafted head; back and sides painted again | Drop proposed: kept "on demand" only in the prototype, minutes per model, and they need the duels below |
| Smoothing, sharpness, crisp metal map, automatic straightening, WebP textures | Drop proposed, except automatic straightening: 0.6.0 |
| GLB | Done |
| OBJ and STL | 0.5.0 |
| Rigged GLB and FBX, animations in GLB and FBX, every clip in one GLB | Rigged GLB and FBX, one animation in GLB and FBX: done. Every clip in one GLB: 0.5.0 |

## Quality review

| Feature of the prototype | In the rewrite |
| --- | --- |
| A local vision model marks criteria from 0 to 10; a mark out of 100, capped by serious defects | Done |
| Boards of six views, with the colours and in clay | Done, by the fast renderer |
| Several judges; boards drawn by Blender | Drop proposed: the smallest judge is the only one that fits beside the other models, and the prototype measured the same verdicts on both kinds of boards |
| Duels against the starting export after a refinement | Drop proposed, with the refinements they guarded |

## Rig and animation

| Feature of the prototype | In the rewrite |
| --- | --- |
| Rig by SkinTokens, one to three tries with the best kept, smoothed weights | Done |
| Rig by UniRig | Drop proposed: SkinTokens scored better on nine models of nine |
| Clips from a sentence, several tries ranked by measured defects, loop, the full set (idle, walk, run, jump, attack) | Clips from a sentence, one to four tries ranked by measured defects, loop: done. The animation model is not free for commercial use: it is downloaded only when the user agrees. The full set in one go: 0.5.0 |
| Cloth with spring bones | Drop proposed: still "running-in" in the prototype |

## Pieces and assembly

| Feature of the prototype | In the rewrite |
| --- | --- |
| Splitting a character into pieces; doing one piece again | 0.6.0 |
| Assembly: placing, moving, merging into one mesh and one atlas | 0.6.0 |

## Memory, models, look, access

| Feature of the prototype | In the rewrite |
| --- | --- |
| Memory panel: what is in VRAM, in RAM and on disk; parking or unloading a model | 0.7.0. The control plane already parks and unloads models under a budget |
| A chip per step that names the model; a window that lists the models with licence, size and state on disk | 0.7.0. The licence of each model is already shown |
| Downloading models | Done for real (the prototype's manager was a mock-up); choosing what to download and deleting: 0.7.0 |
| Licence of every file, rolled up from the tools that made it | 0.5.0, with the first model that forbids commercial use |
| Twelve palettes and three skins | Drop proposed: one light and one dark theme |
| Phone layout | 0.8.0 |
| Gate for access from another machine (one token, attempt limits) | 0.9.x |
| Viewer: textured, colour, clay, wireframe | Done |
| Viewer: comparison of two models | 0.8.0 |
