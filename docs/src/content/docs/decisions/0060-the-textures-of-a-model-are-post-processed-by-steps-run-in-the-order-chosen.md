---
title: "ADR 0060: The textures of a model are post-processed by steps run in the order chosen"
description: The 2D projection, the head drawn again and the 3D repaint are three steps that are each turned on or off and run in the order the person gives, each on the model of the step before and each kept as a version; every job that writes a model hands the cut-out picture on, and a new task projects the picture onto a model that exists.
sidebar:
  label: "0060 Ordered post-process steps"
---

**Status:** Proposed · amends
[0055](0055-the-picture-is-laid-onto-the-head-only-after-the-head-is-drawn-again.md) and
[0056](0056-a-chain-step-may-be-given-several-files-of-the-job-before.md) · **Date:** 2026-12-09

## Context

Three things bring the source picture back onto the textures of a model: the projection of the
picture where it sees the surface (2D), the head drawn again and laid back ([ADR
0055](0055-the-picture-is-laid-onto-the-head-only-after-the-head-is-drawn-again.md)), and the
repaint of every side ([ADR 0049](0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md),
[ADR 0054](0054-mv-adapter-repaints-a-model-beside-ultratex.md)). The forms offered them as one
choice, **Projection**: none, 2D, head or 3D, one at a time. The only combination was a switch of
the repaint, "Add the 2D projection on top".

The owner asked to combine them: tick any of the three, choose the order they run in, and keep
each result.

Two things stood in the way.

- **The picture.** The projection, the repaint and the cut of a head all need the cut-out source
  picture. A generation writes it beside its model and an export hands it on ([ADR
  0056](0056-a-chain-step-may-be-given-several-files-of-the-job-before.md)); a repaint and the
  projection of a head did not, so nothing could follow them.
- **The 2D projection had no job of its own.** It ran inside a generation or an export, while
  they bake, and inside a repaint. It could not run on a model that exists, so not after a head.

## Decision

1. **Three steps, each on or off, in an order.** The forms that make a model (the Generate
   dialog, the form under a picture, Export again) show one list, **Post-processing**: 2D ·
   front, Head · redrawn, 3D · every side. Each row has a switch, and arrows that move it up or
   down. The rows that are on run from top to bottom. The default is what it was: the 2D
   projection alone.
2. **Each step is a job on the model of the step before it, and a version.** The steps are
   chained one under the other ([ADR 0022](0022-a-chain-is-steps-carried-by-a-job.md)); the rig,
   when one is asked, follows the last. Nothing is merged or replaced: the model as each step
   left it stays in the list of versions.
3. **A 2D projection that comes first is the generation's own.** The generation, or the export,
   projects the picture while it bakes, as before: its `reproject` is true when the first step
   that is on is the 2D projection, false otherwise. No job, no extra version.
4. **A new task, `shape.project`, is the 2D projection of a model that exists.** It takes
   `source_model`, `source_picture` and `rasteriser`, and runs the projection of an export
   (`reproject.py`) on the texture the model has. The mesh, its UV layout, its normal map and its
   metalness and roughness are kept: only the base colour changes. As in an export, the picture
   is laid where it faces the surface and the colours of the rest are brought towards its
   palette, so that the sides agree with the front. A picture that does not fit
   the model closely enough is left out, as it is in an export: the job succeeds, writes the
   model with the texture it had and says why in its facts, so that the steps after it still
   run; the interface names that version as not applied. It declares a model that is code,
   `glaise-projection` (role `projection`, Apache-2.0, nothing to download, 4,096 MiB of VRAM,
   9,000 MiB of RAM), so that its memory is planned.
5. **Every job that writes a model hands the cut-out picture on.** `shape.repaint`,
   `shape.project` and `shape.head_project` write `cut_out.png` beside their model and declare it
   as their `cut_out` artefact, as a generation and an export do. The step after them is given it
   by its role (a repaint, a projection) or reads it beside its model (the cut of a head).
6. **A chained repaint paints and nothing else.** In a chain its `reproject` is false: the
   picture on top of the painting is the 2D step placed after it. The parameter stays for a
   repaint asked on its own, from the card of a repainted or assembled model.
7. **No order is refused.** Where two steps reach the same texels, the later one covers the
   earlier: the form says so and leaves the choice.
8. **A 3D worker from before this record keeps working.** Without `shape.project` in its
   manifest, a worker hands the picture on after a generation only. The interface then runs the
   2D projection first or not at all, and one job after the model at most, as before the list,
   and says so under the step it leaves out.

This amends ADR 0055 on two points: the head and the projection of the generation may be on
together, and an export again offers the head as a generation does. It completes ADR 0056: the
cut-out is handed on by every job that writes a model, not by the generation and the export only.

The chain protocol does not change, and neither does the worker protocol.

## Measurements

RTX 5090, 9 December 2026, the stack built from this change, one request each (a picture of a
knight, its model, then the steps), every job succeeded:

- **Every side, the head, the picture** on 930,000 triangles with a 4K texture: the repaint
  (UltraTex, colours and materials) took 32 s, the three jobs of the head 20 s, the projection
  8 s. The cut of the head found the cut-out beside the repainted model, and the projection was
  given the one the head handed on.
- **The picture with the model, the head, every side, the picture again** on 58,000 triangles
  with a 2K texture: the head 8 s, the repaint 18 s, the projection 4 s.
- **`shape.project` alone** peaks at 3,232 MiB of VRAM on the first model and 1,634 MiB on the
  second (3 s with nvdiffrast as the bake engine); the process peaks at 7,214 to 8,549 MiB of
  RAM. The picture fitted the model as it does in an export (silhouettes overlapping at 0.935 and
  0.939) and gave 21 % and 17 % of the texture its colours.
- **The smoke test** (`task test:gpu`, 72 checks, all passed) chains the projection after an
  export of its teapot. The picture does not fit that model closely enough (0.814, where 0.84 is
  asked), in the export as in the projection: the job succeeds and leaves the texture as it was.
  There the process peaked at 19,675 MiB of RAM, of which about 18,000 are TRELLIS.2, which the
  worker keeps parked in memory beside the job.

On the first model the projection of the head peaked at 2,396 MiB of VRAM, above the 1,024 MiB
that `glaise-head` declares from a measure on a lighter model: left as it is here, to be looked
at on its own.

## Consequences

- One request may ask for a picture, its model, a repaint, a redrawn head, a projection, then a
  rig and its clips: 22 steps at most with every clip, under the 32 a plan may hold.
- Three steps on a model are five more jobs and three more versions, each a GLB with its own
  textures, and a copy of the cut-out picture in each folder.
- An order can waste work. A repaint after the 2D projection paints over what the projection
  brought, where its six views see the model: the projected model stays as the version before.
- "3D with the 2D projection on top" is now two jobs and two versions where it was one. The
  projection finds the camera of the picture again, a few seconds on a dense mesh.
- Options and presets saved in the browser before the list are read as they were meant: a 3D
  repaint with the projection on top becomes the repaint then the projection. A preset now keeps
  the steps that are on and their order.
- The Models window lists one more model that is code, with nothing to download.

## Alternatives considered

- **Keep one choice and add the combinations to it.** Three steps make fifteen ordered
  combinations: a list of them reads worse than three switches and two arrows.
- **A fixed order** (every side, then the picture, then the head: from the widest to the finest).
  Simpler, and often the best order. The owner asked to choose, and the versions are there to
  compare what an order gives.
- **One job that runs every step in the shape worker.** The head needs the image worker in the
  middle, and the versions between the steps would be lost.
- **Keep the repaint's own projection for "3D then 2D".** One job less, but two ways to ask for
  the same thing in a chain, and no version of the painting alone.
- **Drag and drop to order the rows.** Arrows work with a keyboard and on a phone with no more
  code, and three rows need no more.

## Not done

- The steps on a model that exists (a version picked in the list): only a generation and an
  export chain them. A repaint alone has its card.
- The cut of a head is still not given the cut-out as a file of its step: it reads it beside its
  model, as ADR 0055 decided.
