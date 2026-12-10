---
title: "ADR 0061: UltraTex is not trained again on FLUX.2 klein 4B"
description: A repaint as good as UltraTex's that may be used commercially would need UltraTex's LoRAs trained again on FLUX.2 klein base 4B, since nobody publishes them; the cost, the uncertain result and the narrow gain decide against it, and MV-Adapter stays the painter for commercial use.
sidebar:
  label: "0061 No UltraTex on 4B"
---

**Status:** Rejected · **Date:** 2026-12-09

Concerns the two painters of the repaint: UltraTex ([ADR
0049](0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md)) and MV-Adapter ([ADR
0054](0054-mv-adapter-repaints-a-model-beside-ultratex.md)). Nothing in them changes.

## Context

The owner finds MV-Adapter's repaints much weaker than UltraTex's, and asked whether a quantised
model of the FLUX family could give UltraTex's results.

- **UltraTex already is one.** It runs FLUX.2 klein base 9B in INT8 ConvRot (9.4 GB instead of
  18.2). What keeps it from commercial use is not its format but its licence: the 9B model is
  under the FLUX Non-Commercial License. UltraTex's own LoRAs are MIT.
- **Its memory is mostly not weights.** Painting six views of 1024 pixels takes 14.8 GiB of VRAM;
  six views of 2048 take 25.6 GiB with the same weights. A stronger quantisation would shrink the
  weights only.

What a painter of the same quality would need to be usable commercially was searched on 9 December
2026:

| Candidate | Painter weights | Base model's licence | Commercial use |
| --- | --- | --- | --- |
| UltraTex on FLUX.2 klein base 9B (what Glaise3D runs) | colours, metalness and roughness | FLUX Non-Commercial License | no |
| UltraTex on FLUX.2 klein base 4B | **not published**: upstream's code has a configuration for it, only the 9B and FLUX.1-dev weights were released ([request upstream](https://github.com/yiboz2001/UltraTex/issues/9)) | Apache-2.0 | would be |
| [UltraTex ported to Qwen-Image 2.1](https://huggingface.co/orwelian84/UltraTex-Qwen-Image-2.1) | colours only, MIT | Qwen research licence | no |
| FLUX 3 Klein | no texture painter exists | conditional | — |

The only way left is to train UltraTex's LoRAs again on [FLUX.2 klein base
4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-base-4B), from [UltraTex's
dataset](https://huggingface.co/datasets/YiboZhang2001/G-buffer-TexVerse), which is CC0 (23.6 TB
in all, in archives of about 15.6 GB, of which a part would do). The Qwen port gives the scale: 15,000
steps of one sample at 1024 pixels, for the colours alone.

## Decision

**Glaise3D does not train a painter of its own.** UltraTex stays the default painter and MV-Adapter
the one whose results may be used commercially.

The reasons:

- **The cost.** Estimated, not measured: a night to two days of the RTX 5090 per LoRA (colours,
  then metalness and roughness), the card unusable for anything else meanwhile; a training and
  comparison bench to build and keep; the dataset to download.
- **The result is uncertain.** Nothing says a 4B model paints as well as the 9B one; the training
  could end weaker than UltraTex, for all that cost.
- **The gain is narrow.** It only matters to someone who sells what they make. For anyone else
  UltraTex is already the best painter Glaise3D offers.
- **Publishing weights is a commitment** of its own (an account, a model card, support), which the
  project does not take for this.

## Consequences

- A commercial repaint stays MV-Adapter's: colours only, below UltraTex's quality.
- A sharper repaint is sought in how the painters already offered paint (larger views, less memory
  per view), not in a new model.
- This is reconsidered if UltraTex weights for FLUX.2 klein 4B, or another texture painter of the
  same quality, are published under a licence that allows commercial use: it would become a third
  painter of the repaint, chosen per request ([ADR 0029](0029-a-task-runs-with-one-of-several-models.md)).

## Alternatives considered

- **Train on FLUX.2 klein base 4B**, with a short trial first (about an hour of GPU, one archive of
  the dataset) to measure the time per step before deciding on the full training. Given up with
  the rest, for the reasons above.
- **Use the Qwen-Image 2.1 port.** It paints the colours only and its base forbids commercial use,
  as UltraTex's does: no gain over UltraTex.
- **Quantise UltraTex further (4 bits).** It would save a few GB of weights, not the memory of the
  views, and would not change the licence.
