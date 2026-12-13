---
title: "ADR 0067: Offer NeDO alongside Blender for cloth simulation"
description: Keep the garment format and select the solver through the animation worker task.
sidebar:
  label: "0067 NeDO cloth simulation"
---

**Status:** Proposed · **Date:** 2026-12-12

## Context

The same fitted garments should work with Blender and with the
[Neural Deformable Optimizer from Jingyu Zhou and coauthors](https://github.com/zhojyu/nedo).
The scheduler reserves the GPU by task. Blender runs on the CPU.

## Decision

Keep `cloth.simulate` as the default. The real animation worker advertises `cloth.nedo`
on the GPU lane with the same input schema. The interface offers the choice when it sees
that task. Both use the cuts, rig, settling sequence and morph export from
[ADR 0066](0066-clothes-are-cut-to-the-collider-of-a-rig-and-simulated-by-blender.md).

Bundle the pinned Apache-2.0 inference source and December 8 checkpoint in the worker.
Load them only in the short-lived simulation process. Warp (Apache-2.0) and trimesh (MIT)
support contact queries. Triton compiles GPU helpers on first use and caches them on
the models volume. No UniMate weights are needed for simulation.

## Consequences

The worker image grows and needs a C compiler. NeDO solves all garments together, keeping
their individual density, bending stiffness and attachments. Only closed body and head meshes
participate in ray parity queries. Open limb ends and cloth panels can misclassify distant
vertices as interior and launch them away from the character. Limit body contacts to 25 mm.
Simulate in the horizontally translating pelvis frame, then restore the clip displacement
on each exported frame. The breeze is a periodic lateral impulse.
Results can differ between solvers. A GPU error fails the job so the user knows which
solver produced each result.
