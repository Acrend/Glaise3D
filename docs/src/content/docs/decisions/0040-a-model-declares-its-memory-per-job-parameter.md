---
title: "ADR 0040: A model declares its memory per job parameter"
description: Worker protocol 1.4 lets a model declare the figures that hold from some value of a job parameter up; the planner plans each job with the figures of its own parameters.
sidebar:
  label: "0040 Memory per job parameter"
---

**Status:** Accepted · **Date:** 2026-12-06

Amends [ADR 0024](0024-the-memory-budget-is-detected-and-models-are-managed-from-the-interface.md).

## Context

A model declares two pairs of figures: its full need and, optionally, a reduced need, the least
memory it works with when its parts take turns on the GPU
([ADR 0024](0024-the-memory-budget-is-detected-and-models-are-managed-from-the-interface.md)).
The planner takes the full need when it fits the budget and the reduced one otherwise. It never
looks at the job.

For TRELLIS.2 that is wrong for one job in three. Its reduced need, 5800 MiB, was measured on
grids of 512 and 1024. A 1536 grid peaks at 9364 MiB under the same cap and runs out of memory
under less. Measured with `scripts/gpu-memory-tiers.sh` on an RTX 5090, two things follow:

- under a budget below about 9.4 GiB (the 6700 MiB tier, or an 8 GB card), a 1536 job is
  planned at 5800 MiB, starts, and fails for lack of memory 44 to 80 seconds later, when the
  planner exists to refuse it at once;
- under a budget between about 9.4 and 15.5 GiB, the planner frees only 5800 MiB, so a judge
  resident on the card stays beside the job, and the two together exceed the budget.

Raising the model's reduced figure to 9400 MiB would fix 1536 and refuse grids of 512 and 1024
on cards where they run.

## Decision

- **Worker protocol 1.4, additive.** A model may declare `needs`: a list of entries, each with
  a parameter name (`param`), a threshold (`at_least`), a full need (`memory`) and an optional
  reduced need (`reduced_memory`). An entry applies to a job whose parameter is a number of at
  least the threshold. An absent list, or an empty one, changes nothing.
- **The planner plans with what the job needs.** A pure function of `glaise-core`, `job_need`,
  takes the model and the parameters of the job, completed with the defaults of the task's
  schema (the worker runs with them); a value outside the `enum` of its schema is left out, so
  that the worker's refusal is not reported as a lack of memory. With no entry applying, the
  model's own figures hold. Otherwise the job is planned with the largest of the applying
  entries' figures, and it has a reduced mode only when every applying entry declares one. The
  rule that chooses between full and reduced, and the rule that moves other models, are
  unchanged.
- **Only the job about to run is planned this way.** A model held by an idle worker is still
  counted with its own figures, or with what its worker reports when that is more.
- **The shape worker declares its 1536 grid:** from `resolution` 1536 up, TRELLIS.2 needs
  9400 MiB in reduced mode. Its full figure stays the same. Its INT8 version declares no entry:
  it always works at 1024.

## Alternatives considered

- **Raise the reduced figure of TRELLIS.2 to 9400 MiB.** One number to change, but it refuses
  grids of 512 and 1024 on 8 GB cards, where they run.
- **One model per grid size.** Three TRELLIS.2 entries in the Models window for one set of
  files, and a choice of grid that belongs to the job would become a choice of model.
- **Let the worker refuse a job it cannot run.** It knows its parameters, but it learns them
  only once the job is sent, after the planner has kept or moved the other models. Moving them
  is the planner's work.
- **A formula of the parameters**, such as a need that grows with the square of the grid. More
  exact between measured points, but there are three grid sizes, and a table of measured
  thresholds is something a worker author can read and check.

## Consequences

- A worker author declares an entry for a parameter that changes the peak, measured like the
  other figures. A worker that declares none is planned as before; a control plane of protocol
  1.3 ignores the entries.
- The thresholds compare numbers only. A parameter given as text, or a choice that is not a
  number, cannot carry an entry.
- What a job reads from a file is not a parameter. A `shape.export` of a latent made on a 1536
  grid is still planned with the model's own figures, because the grid is in the latent, not in
  the request.
- Pixal3D declared no entry at first: it had one figure, 16 GiB, for every grid, and its 1536
  grid had not been measured. Measured on 9 December 2026 at 24,412 MiB, after such a job ran
  out of memory beside the judge's model, it now declares 24,500 MiB from 1536.
- The interface's "fits" marks in the Models window still read the model's own figures: a model
  that fits in reduced mode may still refuse its largest jobs, with a message that names the
  figures of that job.
