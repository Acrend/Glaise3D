---
title: "ADR 0052: TRELLIS.2 INT8 also works at 512"
description: The INT8 version of TRELLIS.2 paints a 512 grid with its texture flow of 1024, conditioned on the picture read at 1024, as ComfyUI does with the same file; a 512 model samples in about 23 s on an 8 GB laptop card.
sidebar:
  label: "0052 TRELLIS.2 INT8 at 512"
---

**Status:** Proposed · **Date:** 2026-12-07

Amends [ADR 0035](0035-int8-convrot-weights-without-comfyui.md), decision 4 ("this version works at
1024"), and the last decision of
[ADR 0040](0040-a-model-declares-its-memory-per-job-parameter.md) ("it always works at 1024"),
which now reads "it never works above 1024".

## Context

Comfy-Org's INT8 file of TRELLIS.2 holds four flows: the structure, the shape at 512 and at 1024,
and one texture flow (`shape2txt`), the one of 1024. Glaise3D concluded that a 512 grid could not be
painted and made every INT8 model at 1024, the slow cascade.

ComfyUI reads the same file and makes 512 models with it: its texture stage always runs `shape2txt`,
conditioned on the picture read at 1024 (`embeds`), whatever the grid. The other local tool built on
ComfyUI made 512 models in a median of 83 s against 140 s at 1024 on the same laptop.

## Decision

- **The INT8 version accepts a 512 grid.** Its texture flow of 512 is the network of 1024, read once
  and named twice.
- **That grid is painted with the picture read at 1024.** TRELLIS.2's own 512 path hands its texture
  flow the reading at 512, which the flow of 1024 was not trained on; for the time of a 512 job the
  INT8 backend wraps the texture step so that it gets the reading at 1024, as ComfyUI does.
- **A 1536 grid still falls back to 1024** on this version: 8 GB cards run out of VRAM there.

## Consequences

- On an RTX 5060 Laptop with 8 GB, a 512 model sampled and decoded in 23 s once warm, against 62 s
  at 1024, with 1.6 GB of VRAM at the peak instead of 3.6 GB.
- A 512 model has about a quarter of the vertices of a 1024 one and coarser colours: it is a draft,
  or a model for a small screen. Its colours follow the picture.
- The texture flow of 1024 was not trained on 512 grids; ComfyUI's results and ours show it paints
  them well, and BF16 TRELLIS.2 keeps its own flow of 512.

## Alternatives considered

- **Download the BF16 texture flow of 512 for this version.** About 2.6 GB more on disk and in RAM,
  on the machine the version exists for.
- **Keep 1024 only.** Every INT8 model pays the cascade, about three times the time of a 512 model.
