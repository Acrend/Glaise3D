---
title: "ADR 0056: A chain step may be given several files of the job before"
description: A step of a chain may list more files of the job it follows, each into a parameter of its own, so that a repaint follows a generation or an export in one request; an export hands on the cut-out picture it found beside its latent.
sidebar:
  label: "0056 Steps given several files"
---

**Status:** Proposed · amends [0022](0022-a-chain-is-steps-carried-by-a-job.md) · amended by
[0060](0060-the-textures-of-a-model-are-post-processed-by-steps-run-in-the-order-chosen.md) ·
**Date:** 2026-12-08

## Context

The owner asked for the repaint of a model ([ADR
0049](0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md), [ADR
0054](0054-mv-adapter-repaints-a-model-beside-ultratex.md)) to be one of the projections offered
where a model is made: in the Generate dialog, under a picture and when a model is exported again.
There, the repaint must follow the generation or the export without the page staying open, as a
step of a chain.

A step is given one file of the job before it ([ADR 0022](0022-a-chain-is-steps-carried-by-a-job.md)).
`shape.repaint` takes two: the model to paint again and the picture it was made from. Both exist
in the job before when it is a generation: its `model`, and its `cut_out`, the picture the
generation cut out and kept beside its latent for the projection. The repaint takes a cut-out
picture as it is (it cuts out only an opaque one). An export has the model but reads the cut-out
from beside the latent without writing it out.

## Decision

1. **A step may list more files of the job before** (`files`): each a parameter and the role of
   an artefact of the finished job, like the step's own `param` and `role`. They come from that
   job only; files of other jobs stay out of chains.
2. **The rule does not change otherwise.** A plan is refused when one of those bindings is
   empty. A step that misses one of its files becomes a failed job that names the first role
   missing, and nothing follows it.
3. **An export hands the cut-out on.** `shape.export` writes the cut-out it found beside its latent
   as its own `cut_out` artefact, whether it projects it or not, so the same step follows a
   generation and an export.

## Consequences

- One request asks for a picture, its 3D model, a repaint and the rig and clips of the repainted
  model.
- Plans written before stay valid: `files` is optional and left out when empty.
- An export folder holds a copy of the cut-out picture, a PNG of the size of the source picture.
- A task that needs the files of several jobs (assembling pieces) still cannot be a step.

## Alternatives considered

- **A step names parameters of earlier jobs to copy** (the `image` of the generation two steps up).
  More general, but the step would then depend on the parameters of jobs further up the line,
  which the rule that builds it (a function of the finished job) does not see, and an export has
  no picture among its parameters.
- **The repaint finds the picture beside the model.** A job would read a file it was not given,
  where every file a job reads is named in its parameters, which is how jobs are linked and how
  files are kept from deletion.
- **The interface asks for the repaint once the model is ready.** The chain would need the page
  open, which ADR 0022 set out to avoid.
