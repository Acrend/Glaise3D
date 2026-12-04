---
title: Performance
description: What the prototype measured for speed and memory, where the time and the memory go, and the optimisation work the rewrite plans, in order.
sidebar:
  order: 5
---

The rewrite has three optimisation goals, in the maintainers' order of priority: memory and speed
at run time, readable structure, and short builds. Structure is covered by the
[overview](overview.md) and builds by [images and build times](images-and-builds.md). This page
covers the first.

## Rules

1. **Measure first.** An optimisation is merged with a before-and-after measurement on the fixed
   subject set, not with an argument.
2. **Quality is part of performance.** A faster step that loses against the result it replaces is
   a regression. The prototype's rule stays: a refinement never replaces its starting point unless
   it wins the comparison.
3. **Memory before speed.** Running out of memory is the failure users meet. A stage that fits is
   worth more than a stage that is ten percent faster.
4. **Repeat before concluding.** Several steps of the chain are not deterministic. One run proves
   nothing.

## Baseline: speed

Measured on the reference machine (RTX 5090 with 32 GB of VRAM, 125 GB of RAM), models already
loaded.

| Stage | Time | Conditions |
| --- | --- | --- |
| Image | 14 to 22 s | |
| 3D model | 60 to 100 s | 1024 resolution, 500,000 faces, 4K texture |
| Re-export from a kept generation | 20 to 60 s | Depends on the face count |
| Judge | about 9 s | Per evaluating model |
| Rig | 35 to 50 s | Per try, plus 20 to 30 s of loading |
| Animation | about 45 s | Four tries of a two-second clip |
| Text to animated character | about 7 min | Twelve queued tasks |

A cold start changes the picture: loading the 3D model alone took about 155 seconds in the
measurement run, more than generating with it.

## Baseline: memory

Peaks per stage from a cold start, summed over the workers at the same instant.

| Stage | VRAM | RAM | Largest VRAM holder |
| --- | --- | --- | --- |
| Image, FLUX | 19.6 GB | 41.6 GB | Prompt rewriting (18.5), not image generation (11.8) |
| 3D at 1024 / 1536 | 6.7 / 11.4 GB | 23.8 GB | 3D worker |
| Export | 6.7 GB | 22 to 24 GB | 3D worker |
| Refined head | 22.5 GB | 41.5 GB | Judge (20.6) |
| Repainted views | 22.5 GB | 44.5 GB | Judge (20.6), image worker (18.7) |
| Rig | 14 to 18 GB | 25 to 27 GB | Closed-mesh export before the rig |
| Animation | 3.0 GB | 9.9 GB | Rig worker |
| Judge, 27B / 12B / 9B model | 22.5 / 15.5 / 12.2 GB | 25.6 / 18.9 / 14.6 GB | Judge |

The complete tables and the experiment ledger are in the [origins report](../history/origins.md).

## Where the time goes

- **Loading and switching models**, far more than computing. The models do not fit in VRAM
  together, so each stage may have to wait for another model to leave and its own to come back.
  The prototype's answer, parking the idle model in RAM, turns minutes into seconds, and is why it
  wants so much RAM.
- **The judge's footprint.** A judgement takes seconds, but the largest judge holds 20.6 GB of
  VRAM and pushes everything else out to run.
- **Exports.** Unwrapping, baking and reprojection run for 20 to 60 seconds per version. The
  freely licensed rasteriser currently doubles a measured export (93 s against 47 s).

The gateway itself is not a bottleneck. Rust is proposed for structure, typed state machines and a
single binary; nobody should expect it to make inference faster.

## Where the memory goes

- **Budgets bound one framework.** The VRAM cap is applied through PyTorch. The judge, which runs
  on llama.cpp, and everything a worker allocates outside PyTorch ignore it.
- **Declared needs are about twice the measured ones.** The gateway reserves 80, 50, 30 and 24 GB
  of RAM to load the image, 3D, judge and rig workers. Measured: about 40, 21 to 24, 8 to 19 and
  4 to 11 GB. Over-reserving evicts models that could have stayed.
- **Leftovers.** After a bake on the freely licensed rasteriser, the 3D worker keeps about 6 GB of
  VRAM, and the large judge cannot load until that worker restarts.
- **Leaks happened.** Two were found and fixed in the prototype: about 46 GB of RAM per reload
  cycle in the image worker, and 70 GB after eight tasks in the 3D worker.

## Planned work, in order

Each item is a hypothesis until its measurement exists.

| # | Work | Expected effect |
| --- | --- | --- |
| 1 | Account for memory per process, as reported by the GPU driver and the system, in the resource manager | Budgets that hold; the basis for every hardware profile |
| 2 | Plan from measured peaks stored with each model, not from constants in code | Fewer needless evictions, more models kept warm |
| 3 | Load weights from disk straight to where they are used, without a full copy in RAM | Lower RAM peaks: the blocker for 16 GB machines |
| 4 | Order the queue to avoid switching models when jobs allow it; pick the judge by profile | Less time spent loading |
| 5 | Make restarting a worker a normal action of the resource manager | No stuck state after a leftover allocation |
| 6 | Test for leaks in the worker SDK: memory returns to its baseline after repeated load, run and unload cycles | Leaks caught in review instead of overnight |
| 7 | Bring the freely licensed rasteriser to the speed of the restricted one | A fully open chain that costs nothing in time |
| 8 | Offer quantised variants of the models where quality holds | The 8 and 12 GB tiers of the [hardware](../guide/hardware.md) page |
| 9 | Push progress as events instead of polling | A more responsive interface; negligible on total time |

## How it will be measured

- **A fixed subject set**, versioned with the benchmark harness. The prototype converged on ten
  subjects for routine runs and sixteen for quality comparisons.
- **Per stage:** wall time cold and warm, VRAM peak and RAM peak sampled per process at device
  level, and the quality verdict against the reference.
- **Results are data:** one file per run, with the machine, the hardware profile and the versions
  of the models, committed for releases so that two versions can be compared.
- **Where it runs:** on a machine with a GPU, before a release. Never in pull-request CI, which has
  no GPU. Pull requests run the same harness against mock workers to keep it working.
