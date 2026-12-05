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
- **No real card of 8, 12 or 16 GB has run any of it.**

The models declare what was measured: the image model 20 GB, or 3.2 GB with its slowest
placement; the shape model 10.5 GB, or 5.8 GB for grids up to 1024. The planner takes the full
need when the budget allows and the reduced one otherwise
([ADR 0024](../decisions/0024-the-memory-budget-is-detected-and-models-are-managed-from-the-interface.md)).
Method and earlier figures are on the [performance page](../architecture/performance.md).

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

If you own an RTX card with 8 to 16 GB and want to help validate a tier: start the real
workers, run `task test:gpu:tiers` with the budget the memory panel shows as detected, and
open an issue with its output.
