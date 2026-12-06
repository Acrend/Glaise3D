---
title: "ADR 0030: Choose background removal independently of the shape engine, and offer Pixal3D"
description: BiRefNet remains the default, with BRIA RMBG-2.0 available by explicit download.
sidebar:
  label: "0030 Shape cutout choice"
---

**Status:** Accepted · **Date:** 2026-12-06

## Context

[ADR 0017](0017-shape-worker-of-free-software.md) made BiRefNet the shape worker's background
remover to allow commercial use of the default chain, and left RMBG-2.0 out. The prototype let
the user choose the background remover and the shape engine, and
[ADR 0029](0029-a-task-runs-with-one-of-several-models.md) lets a task run with one of several
models.

## Decision

**The background remover is chosen apart from the shape engine.** BiRefNet remains the default.
The `shape.generate` task accepts a separate `cutout` parameter for opaque pictures. A picture
that already has transparency bypasses background removal.

The worker lists each cutout as a managed model and keeps one network in RAM. The network
visits the GPU only for inference. Its memory is included in the shape engine's budget.
RMBG-2.0 weights are CC BY-NC 4.0 and require accepting access terms on Hugging Face.
Download them from the Models window, which asks for consent. A job that selects RMBG-2.0
requires a local copy. The worker image contains no weights.

**Pixal3D is a second shape engine.** `shape.generate` and `shape.export` list two engines:
TRELLIS.2 (default) and Pixal3D (`Comfy-Org/Pixal3D` weights, MoGe-2 for the camera, MIT code;
DINOv3 is shared with TRELLIS.2). Pixal3D has its own backend behind the interface of the
TRELLIS.2 one, so export, views and re-export are unchanged: its mesh is rotated to the worker's
Z-up frame (`pixal.to_internal`, checked on the prototype's bench) and its latent records
`engine` and `camera`.

## Consequences

- The default chain is unchanged: BiRefNet and TRELLIS.2.
- The image adds the pinned commits of Pixal3D, NAF, MoGe-2 and utils3d, and compiles natten,
  as the prototype's image does.
- When this record was written, nothing of the Pixal3D path had run on a GPU in this
  repository. **Note of 2026-12-06:** it has run since on the reference machine; its times and
  its memory are on the [hardware](../guide/hardware.md) page.

## Alternatives considered

- **ISNet, which the prototype also used.** Left out for now: it downloads an ONNX file from the
  rembg GitHub releases, and the SDK needs plain URL support before it can manage that file.
