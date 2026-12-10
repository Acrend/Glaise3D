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
   nothing. An export is the exception: in one run of the 3D worker, the same latent and settings
   give the same file ([ADR 0046](../decisions/0046-an-export-gives-the-same-file-twice.md)), so
   two exports can be compared byte for byte.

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

## First measurements of the rewrite

Measured on the same machine on 5 December 2026, through the public API, with the two real
workers of `task up:gpu`. One source picture, one run each: these are first figures, not a
benchmark.

| Job | Time | VRAM peak | RAM peak of the worker |
| --- | --- | --- | --- |
| Image, 1024 x 1024, model not loaded | 25 to 28 s | 18.1 GB | 8.4 GB |
| 3D model, 512 grid, game preset, model not loaded | 106 to 110 s, 45 s of which load the model | 3.6 GB | 23.0 GB |
| 3D model, 512 grid, game preset | 22 s | 3.6 GB | 23.0 GB |
| 3D model, 1024 grid, all-round preset (497,000 faces, 4K textures) | 63 s | 8.7 GB (9.4 GB seen by the driver) | 32.5 GB |
| 3D model, 1536 grid, all-round preset | 117 s | 15.6 GB (16.2 GB seen by the driver) | 34.4 GB |
| Export again from a kept latent, 512 grid, game preset | 5 s | 3.0 GB | 20.6 GB |

VRAM is what PyTorch reserved in the worker's process; the driver's figure for the same process
was read every quarter of a second for the 1024 and 1536 runs. At rest the 3D worker holds
19.6 GB of RAM and a few hundred MB of VRAM: its networks live in RAM and visit the GPU one at a
time.

The 3D model loads in 45 seconds, against 155 in the prototype.

Where the VRAM of a 3D model goes was then measured stage by stage, on a 1536 grid. Sampling
peaks at 4.6 GB. Decoding the latent into a mesh of 22.9 million triangles peaks at 15.6 GB.
Rebuilding the surface during the export needed 15.8 GB, until the export stopped rebuilding on
grids finer than 1024: it now needs 7.5 GB, for a surface 0.0003 cube side further from the raw
one.

The same jobs were run again with PyTorch capped (`set_per_process_memory_fraction`), which makes
it fail as a smaller card would for its own allocations, but not for those of CuMesh and FlexGEMM:

| Grid | Cap on PyTorch | Result | The process, seen by the driver |
| --- | --- | --- | --- |
| 1024 | 7.5 GB | succeeds | 7.6 GB |
| 1024 | 11 GB | succeeds | 9.9 GB |
| 1536 | 11 GB | out of memory while decoding | |
| 1536 | 15 GB | succeeds (two pictures tried) | 13.9 GB |

So a 1024 grid should fit an 8 GB card and a 1536 grid a 16 GB one, as far as VRAM goes. This is
an emulation on a 32 GB card: no smaller card has run it. RAM is the other half of the question:
the worker holds 19.6 GB at rest and 34 GB at the peak, whatever the card.

The rig worker was measured the same day, one run each. Its model lives in a child process that
ends with the job, so the figures are those of the driver for the whole card and of the
container, read twice a second from outside:

| Job | Time | VRAM | RAM peak of the container |
| --- | --- | --- | --- |
| Rig of a model of 56,000 triangles, one try | 46 s | 3.1 GB | 4.9 GB |
| The same, three tries | 53 s | 3.1 GB | 5.6 GB |
| Rig of a model of 480,000 triangles, one try | 79 s | 3.1 GB | 6.8 GB |

Most of a rig's time is spent starting: about 40 seconds to read the weights and start Blender,
then 2 to 3 seconds per rig drawn. Three tries cost little more than one, which is why they
share one child process. Between two jobs the worker holds nothing: no VRAM, about 100 MB of
RAM.

The animation worker was measured the same way, on a character of 57,000 triangles and 65
bones, one run each:

| Job | Time | VRAM | RAM peak of the container |
| --- | --- | --- | --- |
| A clip, one try | 29 s | 1.1 GB | 3.8 GB |
| A clip, four tries | 65 s | 1.1 GB | 3.8 GB |
| Four tries that stay on the spot, drawn again (eight clips) | 128 s | 1.1 GB | 3.8 GB |
| A clip for a model of 480,000 triangles, two tries | 104 s | 1.1 GB | 3.8 GB |

A job is four child processes: two read the skeleton (5 s), one draws the movements (15 s for
one, 35 s for four), one applies them to the model with Blender (3 to 4 s per clip, 12 s on the
heavy model). Retouching and measuring a clip takes 1 to 2 s. A cancelled job stops within half
a second. The 3.8 GB is the highest value over all these jobs, not one per job.

## Where the time goes

- **Loading and switching models**, far more than computing. The models do not fit in VRAM
  together, so each stage may have to wait for another model to leave and its own to come back.
  The prototype's answer, parking the idle model in RAM, turns minutes into seconds, and is why it
  wants so much RAM.
- **The judge's footprint.** A judgement takes seconds, but the largest judge holds 20.6 GB of
  VRAM and pushes everything else out to run.
- **Exports.** Unwrapping, baking and reprojection run for 20 to 60 seconds per version. The
  prototype's freely licensed rasteriser doubled a measured export (93 s against 47 s). The
  rewrite's costs 3 to 7 s more than nvdiffrast on a game export, almost nothing on an all-round
  one, and up to half a minute on an export of 2 million triangles, nearly all of it in the
  search of the hidden walls ([hardware](../guide/hardware.md)).

The control plane itself is not a bottleneck. Rust was chosen for structure, typed state machines
and a single binary ([ADR 0005](../decisions/0005-rust-control-plane-python-model-plane.md)); nobody
should expect it to make inference faster.

## Where the memory goes

- **Budgets bound one framework.** The VRAM cap is applied through PyTorch. The judge, which runs
  on llama.cpp, and everything a worker allocates outside PyTorch ignore it.
- **Declared needs are about twice the measured ones.** The prototype's gateway reserves 80, 50, 30
  and 24 GB of RAM to load the image, 3D, judge and rig workers. Measured: about 40, 21 to 24, 8 to
  19 and 4 to 11 GB. Over-reserving evicts models that could have stayed.
- **Leftovers.** After a bake on the freely licensed rasteriser, the 3D worker keeps about 6 GB of
  VRAM, and the large judge cannot load until that worker restarts.
- **Leaks happened.** Two were found and fixed in the prototype: about 46 GB of RAM per reload
  cycle in the image worker, and 70 GB after eight tasks in the 3D worker.

## Work on speed and memory, in order

Each item that is not done is a hypothesis until its measurement exists.

| # | Work | Expected effect | State |
| --- | --- | --- | --- |
| 1 | Account for memory per process, as reported by the GPU driver and the system | Budgets that hold | Not done |
| 2 | Plan from the needs declared with each model, not from constants in the control plane | Fewer needless evictions, more models kept warm | Done: each worker declares the needs of its models, and the planner reads them |
| 3 | Load weights from disk straight to where they are used, without a full copy in RAM | Lower RAM peaks: the blocker for 16 GB machines | Not done |
| 4 | Order the queue to avoid switching models when jobs allow it | Less time spent loading | Not done |
| 5 | Make restarting a worker a normal action of the control plane | No stuck state after a leftover allocation | Not done |
| 6 | Test for leaks in the worker SDK: memory returns to its baseline after repeated load, run and unload cycles | Leaks caught in review instead of overnight | Not done |
| 7 | Bring the freely licensed rasteriser to the speed of the restricted one | A fully open chain that costs nothing in time | Mostly done: the textures bake as fast; the search of the hidden walls is 4 to 6 times slower, a few seconds per export |
| 8 | Offer quantised variants of the models where quality holds | The 8 and 12 GB tiers of the [hardware](../guide/hardware.md) page | Done for the image models (NF4, GGUF files, and an FP8 text encoder for FLUX.2 klein, [ADR 0063](../decisions/0063-flux-2-klein-reads-its-text-encoder-in-fp8.md)); the other roles have none |
| 9 | Push progress as events instead of polling | A more responsive interface; negligible on total time | Done towards the interface (server-sent events); workers are polled, by design |

## How it is measured

There is no benchmark harness in the repository. The figures of this page and of the
[hardware](../guide/hardware.md) page were taken by hand on the reference machine, through the
public API, on the dates they give: wall time, and the VRAM and RAM peaks each job reports.
`task test:gpu:tiers` repeats the measurement of the image and shape models under smaller VRAM
budgets. None of it runs in pull-request CI, which has no GPU.
