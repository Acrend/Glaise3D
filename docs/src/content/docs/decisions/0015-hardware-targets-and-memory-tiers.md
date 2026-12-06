---
title: "ADR 0015: Hardware targets and memory tiers"
description: Version 1.0 targets NVIDIA RTX 30, 40 and 50 cards, with 8 GB of VRAM and 16 GB of RAM as a bare minimum without guarantee; behaviour adapts through hardware profiles.
sidebar:
  label: "0015 Hardware targets"
---

**Status:** Accepted · partly done (note below) · **Date:** 2026-12-04

## Context

The prototype was developed on one RTX 5090 with 32 GB of VRAM and about 125 GB of RAM. Even
there, the models do not fit in VRAM together. The maintainers want the application usable on
common gaming cards.

## Decision

- **Supported:** NVIDIA RTX 30, 40 and 50 series, on Linux with the NVIDIA Container Toolkit.
- **Bare minimum, without guarantee:** 8 GB of VRAM and 16 GB of RAM. The application starts and
  says plainly which stages are reduced or unavailable.
- **Hardware profiles.** At start-up the control plane reads the GPU model, its VRAM and the
  system RAM, and selects a profile. A profile sets model variants (for example quantised
  weights), resolutions, and whether an idle model is parked in RAM or unloaded. The user can
  override it.
- **Profiles are data**, derived from memory peaks measured per task, not from estimates. The
  tiers and what is known about each are on the [hardware](../guide/hardware.md) page.
- **Small cards are tested on the big one.** The prototype can already cap the VRAM a worker may
  use; benchmark runs use that cap to emulate each tier.

## Consequences

- Every model entry in the registry needs measured memory figures per variant.
- The interface must explain a limitation instead of failing with an out-of-memory error.
- AMD and Intel GPUs and Apple Silicon are out of scope for 1.0.0.

## Alternatives considered

- **Target 24 GB cards and above.** Much less work, and it excludes most potential users.
- **Guarantee the 8 GB tier.** Not honest today: several stages of the chain are known not to fit.

## Not done yet (2026-12-06)

The budget is read from the machine, may be chosen by the user, and the planner picks the full or
the reduced need of a model from it ([ADR
0024](0024-the-memory-budget-is-detected-and-models-are-managed-from-the-interface.md)). **The
selection of a profile is not done:** the application does not choose model variants or resolutions
from the hardware. The Models window offers workflows that the user picks, one of them for an 8 GB
card: since [ADR 0035](0035-int8-convrot-weights-without-comfyui.md) it uses the INT8 versions of
FLUX 3 Klein and TRELLIS.2, planned for 8 GB of VRAM and 32 GB of RAM and measured on an 8 GB
laptop card. The table of profiles on the [hardware](../guide/hardware.md) page is still an intent.
