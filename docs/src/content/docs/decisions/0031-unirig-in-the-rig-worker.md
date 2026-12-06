---
title: "ADR 0031: UniRig is an option in the rig worker"
description: UniRig and SkinTokens use the same rig task and run in separate Python environments.
sidebar:
  label: "0031 UniRig"
---

**Status:** Accepted · **Date:** 2026-12-06

## Context

The prototype offered UniRig when a SkinTokens skeleton did not suit the model. SkinTokens
scored better on all nine models in the prototype's comparison and remains the default.
[ADR 0021](0021-rig-and-animation-workers.md) specified one tool per worker before the SDK
supported model choice.

## Decision

In the rig worker, supersede the one-tool limit in ADR 0021. Both tools serve `rig.generate`
and have the `rig` role. UniRig predicts the skeleton, predicts weights, then transfers the
rig onto the original textured GLB. The worker applies the same measurements, smoothing,
selection and FBX export as it does for SkinTokens.

The worker protocol uses `source_model` for the GLB path and `model` for model selection. The
control plane continues accepting legacy jobs with the GLB path in `model`.

UniRig runs as child processes in its own locked Python environment in the rig image. The
image pins the prototype's code revision and reuses the flash-attn wheel built for SkinTokens.
The model loader manages the two MIT UniRig checkpoints and the OPT architecture configuration
from pinned Hub snapshots. The UniRig processes read those files locally during inference.

## Consequences

UniRig adds about 5.8 GB of model files when selected. The prototype measured 5.18 GiB of VRAM
and 7.08 GiB of RAM for the rig worker during the UniRig run. The two tools release the GPU when
their child processes exit.
