---
title: "ADR 0049: UltraTex repaints a model in the shape worker, for 1.0"
description: The UltraTex repaint that ADR 0045 left for after 1.0 is offered in 1.0, as a task of the shape worker run in its own process, from Comfy-Org's repackaged files (12.1 GB, no account, no text encoder), the base colour in 4 steps and the metalness and roughness in 8.
sidebar:
  label: "0049 UltraTex in 1.0"
---

**Status:** Proposed · **Date:** 2026-12-07

Amends [ADR 0045](0045-ultratex-may-repaint-a-model-and-direct3d-v3-waits.md), decision 3: the
repaint comes before 1.0 instead of after, runs inside the shape worker instead of a worker of
its own, and may paint the metalness and roughness as well as the base colour. Decisions 1 and
2 of ADR 0045 (TRELLIS.2 stays, Direct3D-V3 waits) are unchanged.

## Context

ADR 0045 measured UltraTex on three models of the owner's library: it paints a model cleanly
from every side, where TRELLIS.2 guesses blurred colours for what the picture does not show. It
left the repaint for after 1.0 because, as prototyped, it cost a lot:

- **35.5 GB to download** behind two Hugging Face gates (FLUX.2 klein base 9B and the FLUX.2-dev
  autoencoder), 16.4 GB of which is a text encoder, Qwen3-8B, used only to encode an empty
  prompt;
- **about 32 GiB of RAM** (Qwen3-8B and the 9B model on the CPU together), and 30 to 60 s of CPU
  work per loading to merge the LoRA and quantise the model to fp8;
- **125 to 250 s per model**, 65 to 95 s of it sampling (25 steps with classifier-free guidance);
- **a second Python environment** (upstream pins versions that do not run on RTX 50 cards), as
  a separate worker running upstream's scripts in a child process.

Since then, Comfy-Org published
[`Comfy-Org/UltraTex`](https://huggingface.co/Comfy-Org/UltraTex), a repackaging of the authors'
release for ComfyUI, with no gate. Its files were compared with the ones the prototype ran (on
the machine of the owner, 2026-12-07):

| File | Size | What it is |
| --- | --- | --- |
| `diffusion_models/flux-2-klein-base-9b_int8_convrot.safetensors` | 9,003 MiB | the 9B model in INT8 ConvRot, the format the shape and image workers already read ([ADR 0035](0035-int8-convrot-weights-without-comfyui.md)); the bf16 file of the same repository is identical, byte for byte, to Black Forest Labs' gated one |
| `embeddings/flux-2-klein-9b_empty_prompt.safetensors` | 24 MiB | the encoding of the empty prompt by Qwen3-8B, which replaces the text encoder |
| `vae/ultratex_flux2_vae_fp32.safetensors` | 321 MiB | the FLUX.2 encoder with UltraTex's own decoder: tensor for tensor, the FLUX.2-dev encoder and upstream's `decoder.pt` |
| `loras/ultratex_flux2_klein_9b_albedo_lora_bf16.safetensors` | 456 MiB | the authors' LoRA for the base colour, identical to theirs |
| `loras/ultratex_flux2_klein_9b_metallic_roughness_lora_bf16.safetensors` | 456 MiB | the authors' LoRA for the metalness and roughness, which the prototype did not run |
| `loras/flux-2-klein-9b_distill_lora_avg_rank_345_bf16.safetensors` | 1,865 MiB | a distillation LoRA that brings the base model down to a few steps |

The workflow published with them paints the base colour in **4 steps with the distillation LoRA
at half strength**, and the metalness and roughness in 8 steps.

Two more facts came from reading upstream's inference. With an empty prompt, the two branches of
classifier-free guidance receive the same input, so the guided prediction is the unguided one:
one branch does the same work as the batch of two upstream runs. And the parts of upstream that
inference needs (the FLUX.2 model, the autoencoder, the token layout, the sparse attention) import
nothing that the shape worker's environment lacks (PyTorch 2.11, Triton 3.6, einops,
torchvision); only its scripts import the training libraries.

## Options

1. **Keep ADR 0045**: a separate worker after 1.0, with upstream's scripts in a child process.
2. **A task of the shape worker, in 1.0**, with Comfy-Org's files, upstream's model code
   imported from its package, and an inference loop of our own.
3. **Go through ComfyUI**, which already runs these files. Rejected for the reasons of ADR 0035:
   a second application inside the worker, its own model management and memory policy.

## Measurements (option 2)

The painter (`glaise_shape/ultratex.py`) was run in the shape worker's image on the fox of ADR
0045, with the normals the prototype rendered, on an RTX 5090 (32 GB) shared with other
processes:

| Pass | Steps | Seconds | PyTorch peak, allocated / reserved |
| --- | --- | --- | --- |
| Base colour, distillation LoRA at 0.5 (the default) | 4 | 28.1, of which 19 s compile the sparse attention kernels the first time in a process | 15.3 / 16.2 GiB |
| Metalness and roughness | 8 | 13.8 | 13.5 / 14.3 GiB |
| Base colour without distillation (for comparison) | 25 | 37.8 | 13.5 / 14.2 GiB |

The model is read in 0.2 s (the INT8 file is mapped, not copied) and moved to the GPU in 0.9 s
with the file in the page cache; it holds 9.1 GiB there. The distillation LoRA, on the GPU during
the base colour pass only, is the difference between the two peaks. RAM peaked at 10.1 GiB.

Then the whole job (`glaise_shape/repaint_job.py`) ran on the fox's own GLB of the owner's library
(496,165 triangles, 4096 textures) and its cut-out picture, both passes and the projection of the
picture included. A first version needed 16.4 GiB reserved: the LoRAs stayed on the card while
the autoencoder ran, and adding a LoRA's output to a layer's made two copies of it. With the
LoRAs kept in pinned RAM and copied to the card layer by layer while the model samples (about
2.3 GB per step of the base colour pass, a fraction of a second), and added in place, the job was
run with PyTorch capped as on a smaller card, as `task test:gpu:tiers` does for the other models:

| Cap | Result | Peak allocated | Seconds |
| --- | --- | --- | --- |
| none | done | 13,715 MiB | 61 |
| 14,000 MiB | done | 13,715 MiB | 65 |
| 13,500 MiB | out of memory, in the autoencoder | | |

Of the 61 s: 22 s find the camera of the picture (the same search an export runs, on a dense
mesh), 26 s paint (both passes; the sparse attention's kernels were compiled in an earlier step of
that process), 12 s draw the normals, bake, project the picture and write the file. RAM peaked at
15.1 GiB, the pinned LoRAs (2.8 GB) included. The board of the result shows the back, the sides
and the top painted as sharply as the front.

The six views painted in 4 steps cannot be told apart from the prototype's 25 steps with
guidance (same layout, same features, same tone; contact sheet in "Where the evidence is"). The
metalness and roughness views are plausible: the fox's fur rough and not metallic, its eyes
glossy.

## Decision

1. **The repaint is in 1.0, as the task `shape.repaint` of the shape worker.** It takes a
   finished model (the GLB of `shape.generate`, `shape.export` or `assembly.merge`) and the
   picture it was made from, and gives a new version of that model: same mesh, same UV layout,
   same normal map, a new base colour and, unless asked not to, new metalness and roughness.
   Texels no view sees keep the model's own colour, brought to the tone of the painting. Then the
   source picture is projected where it sees the surface squarely, as an export does.
2. **Its model is `ultratex`, role `repaint`, from `Comfy-Org/UltraTex` at a pinned revision.**
   Six files, 12,124 MiB. It forbids commercial use (FLUX Non-Commercial License) and is
   downloaded only from the Models window, after the user accepts that licence, as RMBG-2.0 is
   ([ADR 0021](0021-rig-and-animation-workers.md) for the rule). A job that finds it missing fails
   with `model_missing`. The result, and what is made from it, is marked non-commercial through
   the job's model.
3. **It runs in the shape worker's process and environment.** Upstream's package is copied into
   the image at a pinned commit (MIT) and its model, autoencoder, token layout and sparse
   attention are imported from it. The inference is ours (`ultratex.py`): one branch instead of
   the guided pair, the LoRAs applied beside the INT8 weights instead of merged into them (so
   both passes share one copy of the model), the inputs prepared in memory as upstream's dataset
   prepares them from files, progress reported and cancellation honoured at every step. The
   rendering of the six views of the normals and the bake onto the UV layout are ours too
   (`repaint.py`), ported from the prototype onto the worker's rasteriser.
4. **It declares 14,000 MiB of VRAM and 16,000 MiB of RAM** (14,000 at rest), and is planned
   like any model: one at a time in the shape worker, so TRELLIS.2 leaves the worker before
   UltraTex is loaded. A card of 16 GB runs it; it is not part of the 8 GB card workflow.

## Consequences

- No second worker, no second Python environment, no child process: the shape image grows by
  UltraTex's code only (a few hundred kilobytes). The weights are never in the image.
- The download is 12.1 GB instead of 35.5 GB, with no account and no gate. RAM needed falls from
  about 32 GiB to about 16 GiB; the CPU work per loading disappears.
- A repaint takes about a minute on an RTX 5090, half of it painting (plus about 19 s the first
  time in a process, while Triton compiles the sparse attention kernels into the worker's cache in
  `/tmp`), against two to four minutes as prototyped. A third of it is the search of the
  picture's camera; reading the camera an earlier export found is a possible gain, not taken.
- The shape worker now holds two families of models with different code paths. Its `load`,
  `park` and `unload` handle both; the SDK's rule of one model at a time keeps them apart.
- Upstream's inference code is no longer what runs: when UltraTex changes its inference, the
  worker's loop must follow by hand. Its model code is still upstream's.
- Still to measure: a real 16 GB card (the figures above imitate one by a cap), the seams where
  no view looks on more subjects, and the `game` preset's meshes.

## Where the evidence is

On the reference machine, not in the repository:

- `data/dev/repaint/exp_ultratex.py` and `run_exp.sh`: the painter alone;
  `exp_repaint.py`, `run.sh` and `caps.sh`: the whole job, with and without a cap
  (`out/fox_cap*_facts.json`, `out/fox_views.png`);
  `data/dev/repaint/out/fox_compare.jpg`: the prototype's views against the painter's (4 steps,
  25 steps, metalness and roughness); `fox_measures.json`: the figures.
- `data/dev/repaint/inspect_files.py`: the comparison of Comfy-Org's files with upstream's.
- ADR 0045's evidence for the prototype.
