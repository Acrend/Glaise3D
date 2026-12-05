---
title: "ADR 0020: Whoever makes a 3D model draws the views of it"
description: Every export writes a board of six views beside the model, drawn by the worker that made it; the judge reviews a model by reading that board.
sidebar:
  label: "0020 Views of a model"
---

**Status:** Accepted · **Date:** 2026-12-05

## Context

A vision model cannot open a GLB file: to review a 3D model it needs pictures of it, from
several sides ([ADR 0019](0019-the-judge-is-a-worker-around-llama-cpp.md) left that open). The
prototype drew boards of six views, with the colours and in plain clay, by Blender or by a fast
renderer, and measured that the judge gave the same verdicts on both
([origins report](../history/origins.md)).

Three places could draw them here: a Blender worker (which does not exist yet), the browser
(which already shows the model, but then no review can run without a page open), or the worker
that makes the model.

## Decision

1. **Every export writes a board**, `views.png`, beside `model.glb`, as an artefact of role
   `views`: the model from six sides with its colours, then from the same six sides in clay.
   Whatever makes a model later (another engine, an assembly) owes the same artefact.
2. **The shape worker draws it itself**, with the rasteriser it already has for baking
   ([ADR 0017](0017-shape-worker-of-free-software.md)), from the data it is about to write in
   the file. It is a preview and not a render: an orthographic camera, one light, the base
   colour only. It costs well under a second and no dependency.
3. **The judge reads the board.** The task `model.review` takes the path of a board, optionally
   the picture the model was made from and what was asked. It answers with a `Review`, as
   `image.review` does, on the criteria of a model: geometry, all sides, anatomy, fidelity,
   textures. The review joins the creation of the model whose board it names
   ([ADR 0018](0018-a-creation-is-a-line-of-jobs.md)).

## Consequences

- A review of a model needs no other worker, no browser and no second look at the GLB.
- The board is also shown to people, under the model: it is the fastest way to see every side.
- What the board does not show, the judge cannot mark: metalness, roughness and relief maps
  are not drawn.
- Models exported before this decision have no board and cannot be reviewed; exporting them
  again from their latent gives one.
- When a Blender worker exists, a better picture is a change inside whoever draws the board.
  The role of the artefact and the task of the judge stay.
