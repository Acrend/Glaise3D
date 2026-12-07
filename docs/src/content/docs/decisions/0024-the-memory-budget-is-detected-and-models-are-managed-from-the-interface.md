---
title: "ADR 0024: The memory budget is detected, and models are managed from the interface"
description: Without a setting, the control plane derives its memory budget from the card and the RAM it finds; the user can change it, send a model out of memory, and download or delete model files, all through the public API.
sidebar:
  label: "0024 Memory and models"
---

**Status:** Accepted · amended by
[0040](0040-a-model-declares-its-memory-per-job-parameter.md) and
[0042](0042-the-budget-is-detected-while-no-worker-is-busy.md) · **Date:** 2026-12-05

## Context

[ADR 0015](0015-hardware-targets-and-memory-tiers.md) promised hardware profiles: the control
plane reads the machine and adapts. Until now the memory budget existed only as two environment
variables, and the real stack started without them. Without a budget no model ever leaves
memory: on the reference machine the judge could not load while the 3D model still held the
card, and the job failed.

Three more things were only possible by hand: seeing which model is where, sending one out of
memory, and choosing which model files are on disk. The files of the animation model, which
forbids commercial use, were downloaded through a parameter of a job.

## Decision

- **A worker reports the card it sees.** Its memory report gains the name of the GPU, its total
  VRAM and the VRAM the driver reports free for the whole card. The control plane reads the RAM
  of the machine itself.
- **The budget has three origins, in this order:** chosen by the user in the interface and
  saved; configured by the two environment variables; detected. The detected budget is what was
  free when the machine was first seen, counting what the workers themselves hold as free, minus
  a reserve (1 GiB of VRAM; for RAM the larger of 4 GiB and a tenth of the total). The rule is a
  pure function of the core. The answer of `GET /system` says which origin applies and what the
  machine is.
- **A model may declare a reduced need:** the least memory it can work with by sending its parts
  to the GPU in turn. When the full need does not fit the budget and the reduced one does, the
  job starts and the worker, which receives the budget, chooses the reduced way itself. A model
  that fits in neither is refused before anything is loaded, with a message that names both
  figures.
- **Memory is steered through the public API:** parking or unloading the model of an idle
  worker, and changing the budget. The planner stays the only one that moves models on its own.
- **Model files are managed through the public API:** a worker says, for each of its models,
  whether its files are missing, partial or complete and what they weigh; it downloads them on
  request, as a job of a new kind that is followed like a load, and deletes them when the model
  is not in memory. Asking for the download of a model in the window that shows its licence is
  the agreement that a job parameter carried before; that parameter stays for clients of the API.

## Consequences

- The real stack plans its memory by default. A machine that other programs fill at start gets a
  small budget: the interface shows it and lets the user change it.
- Worker protocol 1.2: only additions. A worker of protocol 1.1 keeps working; its models show
  no files and its card is unknown.
- Reduced needs must be measured like the full ones. A model without one is treated as before.
- Model variants (quantised weights for small cards) are not part of this decision: they need
  their own measures and come with the tiers they serve.
- A download is not a job of the library: it makes no creation and has no result to keep.

## Alternatives considered

- **Follow the free memory at every moment.** What other programs use changes, so a budget that
  follows it would be more exact. A worker cannot tell its own memory from that of others
  precisely enough (a CUDA context, a child process), and a budget that moves by itself makes
  refusals impossible to explain. The user can ask for a new detection instead.
- **A download as an ordinary job.** It would queue and show progress for free, and would
  appear in the library as a creation with nothing in it.
