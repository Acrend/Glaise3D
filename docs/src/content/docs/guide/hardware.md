---
title: Hardware
description: The GPUs version 1.0 targets, the memory tiers, and what is actually known today about each of them.
sidebar:
  order: 3
---

> [!IMPORTANT]
> Nothing on this page is a promise yet. Every figure was measured on the prototype or on the
> workers of the rewrite, on a single machine. Smaller cards were imitated on it by a budget;
> no tier below that machine has been tried on real hardware.

## What version 1.0 targets

| | |
| --- | --- |
| GPU | NVIDIA RTX 30, 40 and 50 series |
| System | Linux with Docker and the NVIDIA Container Toolkit. Windows through WSL 2 is expected to work and has not been tested |
| Bare minimum | 8 GB of VRAM and 16 GB of RAM, **without guarantee** |
| Comfortable | 24 GB of VRAM and 64 GB of RAM: the whole chain fits |
| Reference machine | RTX 5090 with 32 GB of VRAM, 125 GB of RAM: where everything was measured |

Out of scope for 1.0: AMD and Intel GPUs, Apple Silicon, and NVIDIA cards older than the RTX 30
series. The decision and its reasons are in
[ADR 0015](../decisions/0015-hardware-targets-and-memory-tiers.md).

The three supported generations are three different GPU architectures (CUDA compute capability
8.6, 8.9 and 12.0). The prototype's images contain compiled code for the last one only; fixing
that is part of the [image plan](../architecture/images-and-builds.md).

## What the prototype measured

The prototype can cap the VRAM and RAM it uses. One night, each stage of the chain was run cold
under three budgets on the reference machine, with memory sampled per process.

| Stage | 8 + 16 GB | 12 + 32 GB | 24 + 64 GB |
| --- | --- | --- | --- |
| Image (FLUX or Qwen-Image, full precision) | no | no | yes |
| 3D at 512 and 1024, exports, decimation | VRAM yes, RAM no (about 23 GB) | yes | yes |
| 3D at 1536 | no | just (11.4 GB) | yes |
| Refined head | no | no | just (22.5 GB) |
| Repainted back and sides | no | no | just (22.5 GB) |
| Quad retopology | only without judge-guided zones | yes with the small judge | just |
| Neural low-poly (LATO.2) | no (8.6 GB) | yes | yes |
| Relief refinement (Hi3D, 1024) | no | no (16.0 GB) | yes |
| Rig | VRAM yes, RAM no | yes | yes |
| Animation | yes | yes | yes |
| Judge, 27B / 12B / 9B model | no | no / no / just | just / yes / yes |

Three things limit how far these results can be trusted:

- **The cap only binds PyTorch.** Memory allocated outside it is not counted: under a 12 GB cap
  the 3D worker really took 14.9 GB, and the large judge took its 20.6 GB regardless. A stage
  that "passed" above its budget passed because the card has 32 GB.
- **The RAM cap acts between tasks, not during one.** The 3D model occupies 21 to 22 GB of RAM
  under a 16 GB budget exactly as it does under 80 GB.
- **Emulation is not a real card.** Each worker also holds about 0.5 GB of GPU context that the
  cap ignores.

## What the rewrite has measured

On the reference machine only, on 5 December 2026, with `task test:gpu:tiers`
(`scripts/gpu-memory-tiers.sh`). A VRAM budget is saved, every model is unloaded, then a
picture and 3D models are asked for. The image and shape workers make PyTorch refuse to reserve
more than the budget, so the large card behaves like a smaller one for them. The two budgets
are what the detection would leave on a 12 GB and on an 8 GB card.

| Job | Budget 10,800 MiB | Budget 6,700 MiB |
| --- | --- | --- |
| Picture, 1024 by 1024 | yes: 8.1 GB, 7 s (components take turns) | yes: 2.5 GB, 5 s (layers take turns) |
| 3D at 512 | yes: 5.3 GB | yes: 3.7 GB |
| 3D at 1024, either export | yes: 5.1 GB | yes: 5.1 GB |
| 3D at 1536, either export | yes: 9.4 GB | no: ends with an out-of-memory error |

Without a budget the picture takes 3 s with 18.1 GB reserved. The figures are peaks of VRAM
reserved by PyTorch.

What these runs do not show:

- **RAM was not capped.** A picture takes 17 to 20 GB of system RAM, a 3D model 21 GB at 512
  and 33 to 37 GB above. As in the prototype, RAM is what keeps 3D out of a 16 GB machine, and
  a 32 GB machine is short for 1024 and 1536.
- **The cap binds PyTorch only.** Each worker also holds a few hundred MiB of GPU context, and
  libraries outside PyTorch are not counted.
- **The judge, the rig and the animation were not run under a budget.** Their models run in a
  child process, which the cap does not reach. Read from the driver while a job ran, their
  workers held 10.7 GB, 3.1 GB and 1.1 GB of VRAM; they declare 12 GB, 4 GB and 2.5 GB. Under
  12 GB the reviews are shown as not fitting, and the rest of the chain is expected to fit.
- **One real card of 8 GB has run the 8 GB card workflow** (below). No real card of 12 or 16 GB
  has run any of it.

The models declare what was measured: the image model 20 GB, or 3.2 GB with its slowest
placement; the shape model (TRELLIS.2) 15.5 GB since the runs below, or in reduced mode
5800 MiB for grids up to 1024 and 9400 MiB for a 1536 grid; Pixal3D 16 GB, and 24.5 GB for a
1536 grid (it peaked at 24,412 MiB on three pictures on 9 December 2026, against at most
15,580 MiB at 1024). The planner takes the figures of the job's own parameters
([ADR 0040](../decisions/0040-a-model-declares-its-memory-per-job-parameter.md)), then the full
need when the budget allows and the reduced one otherwise
([ADR 0024](../decisions/0024-the-memory-budget-is-detected-and-models-are-managed-from-the-interface.md)):
under a budget of less than 9400 MiB, generating on a 1536 grid with TRELLIS.2 is refused at
once instead of failing after a minute. Exporting again a model made on a 1536 grid is still
planned with 5800 MiB: the grid is in its file, not in the request.
Method and earlier figures are on the [performance page](../architecture/performance.md).

The [rewrite's timing runs](../architecture/performance.md#first-measurements-of-the-rewrite)
on the same RTX 5090 took 46 seconds for one rig of a 56,000-triangle model and 29 seconds for
one animation clip. Downloading the default chain takes about 44 GB, as detailed in
[Installing](installing.md#what-the-first-start-downloads).

### Every model of a role, 6 December 2026

On the reference machine, without a budget, through the public API: three prompts per image
model at 1024 by 1024 (seed 7), the three pictures of the default model turned into 3D by each
engine at the default settings, one of those models rigged by each rigger, one picture reviewed
by each judge. The first job after a change of model includes its loading. VRAM is the peak
reserved by PyTorch in the worker; a dash means the model runs in a child process whose peak
the worker does not see.

| Model | First job | Next jobs | VRAM peak | RAM peak |
| --- | --- | --- | --- | --- |
| FLUX.2 klein 4B | 1.2 s (already loaded) | 1.1 s | 18.1 GB | not measured cold |
| FLUX.2 klein 4B NF4 | 8.1 s | 2.9 s | 3.0 GB | 10.5 GB |
| FLUX.2 klein 4B Q8_0 | 8.1 s | 5.0 to 5.5 s | 8.0 GB | 17.5 GB |
| FLUX.2 klein 4B Q4_K_M | 6.7 s | 5.0 s | 8.0 GB | 15.7 GB |
| FLUX 3 Klein | 33.8 s | 21.5 to 23.2 s | 18.3 GB | 48.7 GB |
| FLUX 3 Klein NVFP4 | 24.3 s | 22.7 s | 18.3 GB | 45.4 GB |
| FLUX 3 Klein FP8R | 22.2 s | 20.5 s | 18.3 GB | 45.3 GB |
| Qwen-Image 2.1 Turbo | 25.0 s | 14.5 s | 16.8 GB | 38.0 GB |
| TRELLIS.2 4B | 179 s | 101 s | 7.5 to 13.0 GB | 25.0 GB |
| Pixal3D | 88 s | 56 to 72 s | 15.6 GB | 35.6 GB |
| SkinTokens | 85 s | | — | — |
| UniRig | 159 s | | — | — |
| Qwen3.5 9B (judge) | 2.7 s (already loaded) | 2.4 s | 9.2 GB held | |
| Gemma 4 12B (judge) | 16.2 s | 3.4 s | 13.5 GB held | |
| Qwen3.8 27B (judge) | 18.9 s | 5.4 s | 21.0 GB held | |

What these runs showed:

- **The lighter versions of FLUX.2 klein saved memory, not time** on a card that holds the
  original: they were three to five times slower per picture, because their components always
  took turns on the GPU. Since 10 December 2026 they go on the GPU whole when they fit, as the
  original does (below).
- **The versions of FLUX 3 Klein differ little** in time and not at all in VRAM: the files are
  smaller on disk, and the pipeline holds the same working set.
- **One TRELLIS.2 job of three ran out of memory**, beside a judge that the planner had let
  stay on the card because the shape model declared 10.5 GB. It now declares 15.5 GB.
- **The NVFP4 file of FLUX.2 klein drew only noise** (the judge gave its pictures 7 to 33 out
  of 100, and 100 to every other model's). It is no longer offered. The GGUF files of FLUX 3
  Klein and of Qwen-Image fail to load and are not offered either.
- **The judge does not rank these models**: it gave 100 to every sound picture and model, so
  it catches a broken result and not a difference of quality.

The figures come from one run each, three for the image models: they say what to expect, not
a distribution.

### The versions of FLUX.2 klein on the GPU, 10 December 2026

A version of FLUX.2 klein 4B now goes on the GPU whole when its weights and 5 GiB fit in what is
usable, as the original does, and its components take turns only otherwise; before, they always
took turns. Measured on the reference machine in the worker process (a script that calls the
worker's `load` and `generate`), six pictures at 1024 by 1024 per version (three prompts, two
seeds), without a budget. The first picture of a process takes 16 to 21 s whatever the version.

| Version | Next pictures, taking turns | Next pictures, whole on the GPU | VRAM peak, turns / whole | RAM peak, turns / whole |
| --- | --- | --- | --- | --- |
| FLUX.2 klein 4B | | 1.1 s | / 18.1 GB | / 8.5 GB |
| NF4 | 2.2 s | 1.2 s | 3.0 / 7.9 GB | 8.9 / 8.8 GB |
| Q8_0 | 4.6 s | 1.2 s | 8.0 / 14.8 GB | 16.1 / 9.9 GB |
| Q4_K_M | 4.2 s | 1.3 s | 8.0 / 13.2 GB | 14.4 / 8.3 GB |

- **Where they fit whole, the versions are as fast as the original** and still need less VRAM.
  Whole means their weights and 5 GiB usable: about 9.4 GB for NF4 (a 12 GB card), 15.1 GB for
  Q4_K_M and 16.7 GB for Q8_0 (a 20 or 24 GB card). Below that they take turns as before: under
  a 12,000 MiB budget Q8_0 took turns (8.0 GB, 5.6 s) and NF4 went whole (7.9 GB, 1.2 s).
- **The pictures do not change** with the placement: the same prompt and seed give the same
  picture taking turns or whole.
- The versions declare both figures, so that the planner reserves the larger one only when the
  budget allows it: NF4 8.7 GB whole and 3.4 GB taking turns, Q8_0 16.3 and 8.5 GB, Q4_K_M 14.5
  and 8.5 GB.

### FLUX.2 klein with an FP8 text encoder, 10 December 2026

The same series for **FLUX.2 klein 4B Q8_0 + FP8**, whose text encoder is read in FP8 and cut to
the layers the pipeline reads
([ADR 0064](../decisions/0064-flux-2-klein-reads-its-text-encoder-in-fp8.md)), whole and under a
budget of 7,000 MiB, what an 8 GB card leaves:

| Version | Download | Next pictures, turns / whole | VRAM peak, turns / whole | RAM peak, turns / whole |
| --- | --- | --- | --- | --- |
| Q8_0 + FP8 | 9.2 GB | 3.7 / 1.25 s | 5.0 / 10.6 GB | 10.7 / 9.0 GB |
| Q4_K_M + FP8 (not offered) | 7.6 GB | 2.9 / 1.6 s | 3.7 / 9.0 GB | 9.7 / 7.0 GB |

- **It is the first version of FLUX.2 klein beside NF4 that fits an 8 GB card**: Q8_0 and
  Q4_K_M peak at 8.0 GB when they take turns, because their encoder stays in BF16.
- **Its pictures keep the subject, the framing and the light** of the original's for the same
  prompt and seed; some details are drawn differently (an armour skirt darker, the shape of a
  roof). Against the original's six pictures: 24.8 dB of PSNR on average, Q4_K_M + FP8 23.2 dB,
  Q8_0 alone 36.9 dB, Q4_K_M alone 24.4 dB, NF4 20.7 dB, whose dragons changed shape.
- Casting FP8 weights back to BF16 needs no FP8 arithmetic, so it is expected to run on RTX 30
  cards; no card other than the RTX 5090 has run it.

### FLUX 3 Klein INT8 with upsampler, 10 December 2026

On the reference machine, in the worker process (a script that calls the worker's `load` and
`generate`), six pictures at 1024 by 1024 per version (three prompts, two seeds), without a
budget unless said. The first picture of a process takes 39 to 43 s with rewriting, 22 s without.

| Version | Download | VRAM peak | RAM peak | Per picture | Of which, rewriting the prompt |
| --- | --- | --- | --- | --- | --- |
| FLUX 3 Klein | 37.3 GB | 18.3 GB | 39.7 GB | 15 s | 8 s |
| FLUX 3 Klein INT8 with upsampler | 19.8 GB | 10.3 GB | 24.8 GB | 20 s | 17 s |
| FLUX 3 Klein INT8 (no rewriting, 8 steps) | 10.5 GB | 6.4 GB | 13.6 GB | 2.8 s | |

- **The INT8 version with its upsampler draws what the original draws**: the same subject,
  style and framing for the same prompt and seed, with details drawn differently. Without the
  upsampler the INT8 version draws something else (a dragon in another style, a knight with his
  face shown, a cabin in a forest instead of a diorama).
- **Editing works the same way**: asked to make the dragon deep blue, the INT8 upsampler read the
  picture (its vision layers are INT8 too) and wrote the same kind of caption as the original's,
  and the two blue dragons can hardly be told apart.
- **Rewriting is slower in INT8** (17 s against 8 s): each generated word goes through every
  layer of the 9B upsampler, and the INT8 products are made for many rows at once.
- **Under 12,000 MiB it runs as without a budget. Under 7,000 MiB** (an 8 GB card) it fits, at
  6.7 GB, and takes 130 s per picture: the upsampler streams its layers from RAM for every word.
  It needs 25 GB of RAM in every case.
- [ADR 0065](../decisions/0065-flux-3-klein-int8-also-rewrites-the-prompt.md) has the rest,
  and why the smaller W4A8 file of the upsampler is not read yet.

### The cleaning of an export, 6 December 2026

The same generation exported with and without the removal of the hidden walls
([ADR 0038](../decisions/0038-an-export-drops-the-walls-nobody-sees.md)), on the RTX 5090, a
1024 grid, two models (a knight and a wooden robot), each export run once:

| Export | Walls kept | Walls removed (default) |
| --- | --- | --- |
| Game, 60,000 triangles | 10 to 12 s | 13 to 16 s |
| All-round, 500,000 triangles | 21 to 26 s | 24 to 33 s |
| 2,000,000 triangles | not run | 60 to 130 s |

- The search found 692,000 to 720,000 hidden triangles among the 1.5 million of the
  intermediate mesh (46 to 48 %), in 3.5 to 5 s. For the export of 2 million triangles it ran
  on 6 million and took 15 to 20 s.
- The peak of VRAM did not move: 3.2 to 4.4 GB of PyTorch memory with or without it.
- The files came out about a tenth lighter for the same number of triangles (9.6 MB instead
  of 10.7 MB for the game export of the knight).
- An export without its hidden walls has open edges: 1,300 to 1,800 on a game export, 5,000 to
  7,800 on an all-round one (0 to 2,600 before). With **Close the openings** every export of
  the series came out with none, for 1,400 to 3,700 more triangles and about a second: the game
  export, the Rig preset at 50,000 triangles and an export of 20,000 triangles.
- Looked at side by side, the game export of the knight shows the features of the face and
  the rivets of the armour that the same budget blurred before, and no hole.

### Two rasterisers, 6 December 2026

The same two generations exported with the worker's own rasteriser and with nvdiffrast 0.4.0,
in a shape image built with it
([ADR 0039](../decisions/0039-nvdiffrast-may-be-added-by-who-builds-the-worker.md)), on the
RTX 5090, a 1024 grid, hidden walls removed. This series ran in a container of its own and in
another session than the one above: compare within a row.

| Export | Own rasteriser | nvdiffrast |
| --- | --- | --- |
| Game, 60,000 triangles | 14 to 26 s | 11 to 19 s |
| All-round, 500,000 triangles | 26 to 50 s | 26 to 47 s |
| 2,000,000 triangles | 59 to 139 s | 52 to 106 s |

- Most of the difference is the search of the hidden walls: 3.7 to 5.5 s with the own
  rasteriser and 0.7 to 0.8 s with nvdiffrast on the 1.5 million triangles of the intermediate
  mesh, 16 to 22 s and 4.3 to 4.5 s on the 6 million of an export of 2 million. Baking the
  textures takes about the same time with both, 4 to 15 s.
- The peak of VRAM is the same, 3.3 to 4.5 GB.
- The files are the same: triangle counts within 2 %, sizes within 4 %, the projection of the
  source picture accepted with the same overlap (0.94 and 0.96), and boards that cannot be told
  apart.
- Given 4,000 scattered triangles, the two rasterisers chose the same triangle for 99.5 % of
  the pixels of a 512 picture and 99.9 % of a 2048 one, with weights within 0.0001 where they
  agreed.
- Two runs of the same export differ by up to 5 s: the game export of the knight took 14.0 and
  19.0 s with the own rasteriser.

### The UltraTex repaint, 7 December 2026

A repaint of the fox of the night bench (496,165 triangles, 4096 textures), both passes and the
projection of the picture, on the RTX 5090 with PyTorch capped as on a smaller card
([ADR 0049](../decisions/0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md)):

| VRAM budget | Result | Peak | Time |
| --- | --- | --- | --- |
| None | done | 13.4 GiB | 61 s |
| 14,000 MiB | done | 13.4 GiB | 65 s |
| 13,500 MiB | out of memory | | |

A card of 16 GB runs it, a card of 12 GB does not. Half of the time is painting; the first
repaint after the 3D worker starts takes about 19 s more, while the attention kernels are
compiled. RAM peaks at 15.1 GiB.

### The MV-Adapter repaint, 7 December 2026

The same fox, colours only, without the projection of the picture
([ADR 0054](../decisions/0054-mv-adapter-repaints-a-model-beside-ultratex.md)):

| VRAM budget | Result | Peak | Time |
| --- | --- | --- | --- |
| None | done | 13.7 GiB | 49 s |
| 14,000 MiB | done | 13.5 GiB | 48 s |
| 13,500 MiB | out of memory | | |

A card of 16 GB runs it, a card of 12 GB does not. 22 s of the time is painting, 18 s finding the
picture's camera; reading the model takes 12 s more. RAM peaks at 15.7 GiB.

### Larger painted views, 9 December 2026

Each painted view shows the whole model, so its side limits the detail of the texture. A repaint
can ask for larger views (`view_size`). Measured on the RTX 5090 on a character of 973,372
triangles with a 4096 texture, without the projection of the picture, in a process of its own;
the time is that of a second repaint in the same process, and the peak is what PyTorch reserved,
not a run under a cap:

| Painter | View side | Peak VRAM | RAM | Time |
| --- | --- | --- | --- | --- |
| UltraTex, both passes | 1024 (usual) | 14.8 GiB | 14.7 GiB | 24 s |
| UltraTex, both passes | 1536 | 20.4 GiB | 14.8 GiB | 40 s |
| UltraTex, both passes | 2048 | 25.6 GiB | 14.8 GiB | 72 s |
| MV-Adapter | 768 (usual) | 14.0 GiB | 15.5 GiB | 32 s |
| MV-Adapter | 1024 | 19.5 GiB | 15.5 GiB | 46 s |

MV-Adapter at 1536 ran out of memory on the 32 GB card. At every size the six views agree with one
another and with the picture; the texture is visibly sharper at each step, less so from 1536 to
2048. A card of 24 GB paints UltraTex at 1536 and MV-Adapter at 1024; 2048 needs 32 GB.

### A leaner UltraTex autoencoder, 10 December 2026

At the larger sides, UltraTex's peak is not its 9B model but its autoencoder, which runs in FP32
on each whole view. Two changes to upstream's code lower it: the activation is computed in place,
and the encoder no longer keeps every activation it has computed until it ends. The same knight
(488,870 triangles, 4096 textures), both passes, without the projection of the picture, one process
per run; the peak is what PyTorch reserved, the time includes the first compilation of the
attention kernels, and the difference is that of the painted base colour views to those of the
previous code:

| View side | Peak VRAM before | Peak VRAM after | RAM | Time before | Time after | Views |
| --- | --- | --- | --- | --- | --- | --- |
| 1024 | 14.3 GiB | 13.1 GiB | 14.5 GiB | 44 s | 44 s | PSNR 51.6 dB |
| 1536 | 20.2 GiB | 17.4 GiB | 14.5 GiB | 59 s | 60 s | PSNR 57.1 dB |
| 2048 | 25.6 GiB | 23.7 GiB | 14.5 GiB | | 93 s | |

The views differ by more than 8 levels on 0.1 % of the pixels at 1024 and 0.01 % at 1536, and look
the same. The previous code ran out of memory at 2048 on this card, beside the 6 GB other programs
held; its peak is that of 9 December, on a free card and the larger character. With the
projection of the picture and PyTorch capped as on a smaller card, the repaint at 1024 now runs
under 13,000 MiB and fails under 12,500 (it needed 14,000 before), at 1536 it runs under
18,000 MiB and at 2048 under 24,500. The painter declares 13,500 MiB, 18,500 MiB at 1536 and
25,000 MiB at 2048, which keeps room for larger models: a card of 20 GB can now paint at 1536, and
2048 still needs more than 24 GB.

## What stands between the prototype and the minimum tier

At 8 + 16 GB, only animation fits in the prototype's default configuration. The obstacles are
known, and they are not where one would guess:

1. **RAM, not VRAM, blocks 3D generation.** The 3D model at 512 stays under 3 GB of VRAM because
   its parts take turns on the GPU. What does not fit is the 21 GB of weights kept in system RAM
   in the meantime.
2. **The image model's text encoder is the peak**, not the image generation itself. A 4-bit
   variant of the open image model (FLUX.2 klein 4B) brought the image step down to 3.0 GB. With
   it, image and 3D both ran under a 6 GB PyTorch cap, on the reference machine.
3. **The local judge does not fit.** The smallest one measured needs 10.3 GB. On a small card
   quality judging has to be switched off or given to a smaller model; that was not measured.

## What the rewrite does, and what is left

The first three points below exist since milestone 0.7.0 of the [roadmap](roadmap.md); the table
of profiles is still an intent, not something the application selects.

- **A budget read from the machine.** At start-up the application reads the GPU, its VRAM and
  the system RAM, and derives a budget. The user can override it in the memory panel.

  | Profile | Machine | Intent |
  | --- | --- | --- |
  | Minimal | 8 GB + 16 GB | Light open chain: 4-bit image model, 3D at 512, no local judge |
  | Standard | 12 to 16 GB + 32 GB | 3D up to 1536, small judge, one model in memory at a time |
  | High | 24 GB + 64 GB | The whole chain, idle models unloaded when needed |
  | Reference | 32 GB + 96 GB or more | The whole chain, idle models parked in RAM for fast switching |

- **Unload instead of park when RAM is short.** Parking a model in RAM is what makes switching
  fast on a large machine, and what makes a 16 GB machine fail.
- **Count real memory.** Budgets are enforced on what the GPU and the system report per process,
  not on what one framework believes it allocated.
- **Explain, do not crash.** A stage that cannot run on the machine is shown as unavailable, with
  the reason and the setting that would make it fit.
- **Test small tiers honestly.** Capped runs on the reference machine come first. A tier is called
  supported only after a run on a real card of that size.

- **The 8 GB card workflow** of the Models window uses FLUX 3 Klein and TRELLIS.2 in INT8
  ([ADR 0035](../decisions/0035-int8-convrot-weights-without-comfyui.md)): about 5.4 GiB of
  transformer and 4.5 GiB of encoder for the image, 5 GiB of flows for the 3D model, read from
  the files their makers publish for ComfyUI. It is planned for 8 GB of VRAM and 32 GB of RAM;
  the prompt is not rewritten, a picture takes 8 steps instead of the 16 that Black Forest Labs
  recommend (as in the ComfyUI workflow that ran these files on such a card) and 3D models are
  made at 512 or 1024. The INT8 decoders keep the temporary tensors used for normalization after
  sparse subdivision in the input precision and process the independent feed-forward layers in
  batches of voxels. This reduces the VRAM needed by dense surfaces. Export rebuilds the surface on
  a 384 grid and reads the colours from the full volume. An RTX 5060 Laptop with 8 GB ran
  it on 6 December 2026: about 5.1 GB of VRAM at the peak, 16 to 17 GB of RAM for a picture
  (two runs out of four reached 22 and 25 GB, not explained yet) and 21 GB for a 3D model; a
  1536 grid ran out of VRAM. With the Windows desktop open the detected budget was 5.1 to
  5.3 GB of VRAM and 21 to 22 GB of RAM. On Windows, give WSL 2 more than its default half of
  the RAM (`memory=28GB` under `[wsl2]` in `%UserProfile%\.wslconfig`), or the budget stays near
  12 GB.

If you own an RTX card with 8 to 16 GB and want to help validate a tier: start the real
workers, run `task test:gpu:tiers` with the budget the memory panel shows as detected, and
open an issue with its output.
