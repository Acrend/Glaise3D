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
| Steps and guidance of the picture | Drop proposed: the image model is distilled to four steps and takes no guidance. The steps and the guidance of the geometry of a 3D model are done, under **Advanced** |
| Framing presets (auto, object, character, free) and the warning about held objects | Done, with a creature preset too |
| Editing a picture by an instruction | Done |
| Starting again from a picture or from its settings | Done |
| Fineness of the 3D model: 512, 1024 or 1536 | Done |
| Choice of the image model | Done in the worker: FLUX.2 klein 4B (default, with an NF4 version computed on load and files to download: Q8_0, Q4_K_M, and Q8_0 with an FP8 text encoder for 8 GB cards, [ADR 0064](../decisions/0064-flux-2-klein-reads-its-text-encoder-in-fp8.md)), FLUX 3 Klein (BF16, NVFP4 and FP8R files, and an INT8 ConvRot version without the prompt upsampler, [ADR 0035](../decisions/0035-int8-convrot-weights-without-comfyui.md), not run on a GPU yet: its repository is gated) and Qwen-Image 2.1 Turbo (generation only, as in the prototype). Each one drew pictures on an RTX 5090; the GGUF files of FLUX 3 Klein and Qwen-Image and the NVFP4 file of FLUX.2 were tried and are not offered |
| Choice of the image model | Done in the worker: FLUX.2 klein 4B (default, with an NF4 version computed on load and files to download: Q8_0, Q4_K_M), FLUX 3 Klein (BF16, NVFP4 and FP8R files, an INT8 ConvRot version without the prompt upsampler, [ADR 0035](../decisions/0035-int8-convrot-weights-without-comfyui.md), and one with its INT8 upsampler, [ADR 0065](../decisions/0065-flux-3-klein-int8-also-rewrites-the-prompt.md)) and Qwen-Image 2.1 Turbo (generation only, as in the prototype). Each one drew pictures on an RTX 5090; the GGUF files of FLUX 3 Klein and Qwen-Image and the NVFP4 file of FLUX.2 were tried and are not offered |
| Choice of the cut-out model, the rasteriser and the 3D engine | Done for the 3D engine (TRELLIS.2, its INT8 ConvRot version at 1024, or Pixal3D) and the cut-out model (BiRefNet by default, RMBG-2.0 on request), [ADR 0030](../decisions/0030-shape-cutout-choice.md). The rasteriser too, where the 3D worker was built with nvdiffrast, [ADR 0039](../decisions/0039-nvdiffrast-may-be-added-by-who-builds-the-worker.md). ISNet: drop proposed |
| A character taken from a photograph (front, back and profile pictures) | Done |
| One switch that chains picture, closed mesh, rig and animations | Done: picture, 3D model, rig and the five usual clips in one request. The closed mesh for rigging is the game export for now |
| Queue with progress, cancellation and clearing | Done |

## Library and versions

| Feature of the prototype | In the rewrite |
| --- | --- |
| One entry per picture, with search, filters that add up and a choice of order | Done |
| Grid or list, keyboard navigation, "new" badge | Done |
| 3D generations kept with their latent; exporting again without generating | Done |
| Exports kept as versions | Done |
| Identity card of a version and "use these settings" | Done |

## Export

| Feature of the prototype | In the rewrite |
| --- | --- |
| All-round preset (500,000 triangles, 4K) and game preset (60,000, 2K) | Done |
| Rig preset (50,000 triangles, openings closed) | Done as a preset of the interface: the game export at 50,000 faces with its openings closed. The worker has no third export preset: closing the openings is a setting of any export ([ADR 0038](../decisions/0038-an-export-drops-the-walls-nobody-sees.md)), and the chain asks for it before a rig |
| The source picture projected onto the texture | Done by a search of the camera without gradients. The prototype's back and side views repainted by an image model are replaced by UltraTex or MV-Adapter, which paint the whole model again from six sides on request ([ADR 0049](../decisions/0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md), [ADR 0054](../decisions/0054-mv-adapter-repaints-a-model-beside-ultratex.md)) |
| A number of triangles chosen freely; normal map | Done, up to 4,000,000 triangles (the prototype stopped at 500,000) |
| Hidden walls removed, loose pieces removed, openings closed | Done, under **Advanced**: the walls no camera sees are removed from every export unless turned off (they were half of each file), loose pieces go below a chosen share of the surface, and the openings are closed on request ([ADR 0038](../decisions/0038-an-export-drops-the-walls-nobody-sees.md)). The watertight reconstruction for printing is not ported |
| Quad retopology | Not done. Drop proposed for 1.0: it needs Blender in the shape worker |
| Neural low-poly (LATO.2), relief refinement (Hi3D) | Drop proposed: both were experimental in the prototype |
| Refined or grafted head; back and sides painted again | Done in another way, as steps of the post-processing of a model, each turned on or off and run in the order chosen ([ADR 0060](../decisions/0060-the-textures-of-a-model-are-post-processed-by-steps-run-in-the-order-chosen.md)): the back and the sides are painted again by the 3D repaint ([ADR 0049](../decisions/0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md)), and the head of a character is cut off, drawn again sharp by the image model and laid back onto its texture ([ADR 0055](../decisions/0055-the-picture-is-laid-onto-the-head-only-after-the-head-is-drawn-again.md)). A head generated apart and grafted onto the body, which changes the geometry: drop proposed |
| Smoothing, sharpness, crisp metal map, automatic straightening, WebP textures | Done, under **Advanced**, with the texture size. WebP textures: drop proposed |
| GLB | Done |
| OBJ and STL | Done, built in the interface ([ADR 0023](../decisions/0023-derived-files-are-built-in-the-interface.md)) |
| Rigged GLB and FBX, animations in GLB and FBX, every clip in one GLB | Rigged GLB and FBX, animations in GLB and FBX, every clip in one GLB: done. One FBX per clip |

## Quality review

| Feature of the prototype | In the rewrite |
| --- | --- |
| A local vision model marks criteria from 0 to 10; a mark out of 100, capped by serious defects | Done. The bench of 7 December found that the default judge gives 100 to most pictures and to every board, flawed or not; a recalibration of its wording is proposed for review |
| Boards of six views, with the colours and in clay | Done, by the fast renderer |
| Several judges | Both review tasks offer Qwen3.5 9B by default, Gemma 4 12B and Qwen3.8 27B, chosen in the interface where a review is asked. Only one judge is loaded at a time |
| Boards drawn by Blender | Drop proposed: the prototype measured the same verdicts on both kinds of boards |
| Duels against the starting export after a refinement | Drop proposed, with the refinements they guarded |

## Rig and animation

| Feature of the prototype | In the rewrite |
| --- | --- |
| Rig by SkinTokens, one to three tries with the best kept, smoothed weights | Done |
| Rig by UniRig | Done: chosen beside the rig button, or through `rig.generate` with `model: "unirig"`. SkinTokens remains the default |
| Clips from a sentence, several tries ranked by measured defects, loop, the full set (idle, walk, run, jump, attack) | Clips from a sentence, one to four tries ranked by measured defects, loop: done. The animation model is not free for commercial use: it is downloaded only when the user agrees. The full set in one go: done |
| Cloth with spring bones | Drop proposed: still "running-in" in the prototype |

UniRig can omit bones such as tails and wings. A new seed can produce a different skeleton.

## Pieces and assembly

| Feature of the prototype | In the rewrite |
| --- | --- |
| Splitting a character into pieces; doing one piece again | Done. The wording of five pieces was redone for FLUX.2 klein 4B, tried on six characters; a shoe may take the colour of the clothes and a bald head loses a beard |
| Assembly: placing, moving, merging into one mesh and one atlas | Done |

## Memory, models, look, access

| Feature of the prototype | In the rewrite |
| --- | --- |
| Memory panel: what is in VRAM, in RAM and on disk; parking or unloading a model | Done, with a budget read from the machine. The image and shape models have a measured reduced mode ([hardware](hardware.md)); the judge, the rig and the animation were not run under a budget |
| A chip per step that names the model; a window that lists the models with licence, size and state on disk | Done |
| Downloading models | Done for real (the prototype's manager was a mock-up), with the choice of what to download and deletion |
| Licence of every file, rolled up from the tools that made it | Done |
| Twelve palettes and three skins | Done: twenty palettes, a palette of your own and the three skins |
| Phone layout | Done with the layout of the prototype; not yet tried on a real phone |
| Gate for access from another machine (one token, attempt limits) | Done, in the control plane itself ([ADR 0027](../decisions/0027-one-token-opens-the-application-to-another-machine.md)) |
| Viewer: textured, colour, clay, wireframe | Done |
| Viewer: comparison of two models | Done |
