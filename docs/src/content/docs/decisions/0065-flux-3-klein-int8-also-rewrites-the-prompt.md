---
title: "ADR 0065: FLUX 3 Klein INT8 also comes with its prompt upsampler in INT8"
description: A second INT8 version of FLUX 3 Klein reads Black Forest Labs' INT8 ConvRot prompt upsampler as well, so that it rewrites the prompt like the original in 10 GB of VRAM instead of 18; the W4A8 upsampler file is assessed and left for later.
sidebar:
  label: "0065 FLUX 3 INT8 upsampler"
---

**Status:** Proposed · measured on an RTX 5090 only · **Date:** 2026-12-10 · extends
[ADR 0035](0035-int8-convrot-weights-without-comfyui.md)

## Context

FLUX 3 Klein is trained on full scene captions: its makers say to always rewrite a short prompt
with an upsampler first. The original runs theirs, Qwen3.5 9B fine-tuned, in BF16 (18.8 GB): that
stage sets its peak of 18.3 GB of VRAM and most of its 40 GB of RAM. The INT8 version of
[ADR 0035](0035-int8-convrot-weights-without-comfyui.md) fits an 8 GB card by leaving the
upsampler out, and its pictures differ in kind from the original's, not only in detail (a dragon
in another style, a knight with his face shown, a cabin in a forest instead of a diorama).

The ComfyUI repository (`black-forest-labs/flux-3-image-klein-comfy`, gated, FLUX Kommunity
License; the upsampler itself is Apache-2.0) also holds the upsampler in two quantised forms:

- `qwen3.5_9b_flux3_prompt_upsampler_int8_convrot.safetensors` (9.75 GB): the format the SDK
  already reads (`glaise_worker.int8_convrot`). Rotation groups of 256 in the language model, 64
  and 16 in the vision tower, all powers of 4. Its tensors are named as transformers names them,
  exactly the set of the BF16 upsampler's, plus a multi-token prediction head (`mtp.`) that
  generation does not use. Read back, each weight lies within 0.9 % of the BF16 one.
- `..._w4a8.safetensors` (6.72 GB), the default of Black Forest Labs' own INT8 workflow: 200
  layers of the language model in `asym_w4a8_int8` (4-bit codes, low nibble first, into a
  16-entry codebook, one FP8 scale per group of 16 and one FP32 scale per row, ConvRot groups of
  256), the rest in INT8 ConvRot.

## Decision

- **A version `flux-3-klein-int8-pup`** takes the INT8 transformer and encoder of
  `flux-3-klein-int8` and the INT8 ConvRot upsampler from the same repository; from the
  upsampler's own repository, only its configurations, processor and tokenizer. It runs the
  pipeline's four stages in turn as the original does, with its 16 steps, which is also what
  Black Forest Labs' INT8 workflow does. `flux-3-klein-int8` stays as it is, for the 8 GB card
  workflow: under a budget of 7,000 MiB the upsampler alone takes two minutes per picture.
- **The image worker reads the upsampler** (`glaise_image.int8.qwen35_upsampler`) as it reads the
  encoder: built empty, INT8 layers attached, the rest assigned, the `mtp.` head left out. Its
  embedding table is rebuilt in BF16 once (1.9 GiB); its output head, not tied to the table,
  stays INT8.
- **INT8 rather than W4A8, for now.** A W4A8 loader is reasonable: the codes decode to the same
  INT8 ConvRot weight the SDK already computes with (`codebook[code] * scale of the group`,
  rounded to INT8, with the row scale), about forty lines and no dependency. Decoded at load it
  saves 3 GB of download and nothing in memory; kept in 4 bits it would save 2.5 GB of memory
  and cost a decode of every layer for every generated token, on a stage that is already the
  slowest. Neither was worth a second loader before this version is tried by people.

## Consequences

- Measured on 10 December 2026 on the RTX 5090, six pictures at 1024 by 1024 (three prompts, two
  seeds), in the worker process:

  | Version | Download | VRAM peak | RAM peak | Per picture | Of which, rewriting |
  | --- | --- | --- | --- | --- | --- |
  | FLUX 3 Klein (BF16) | 37.3 GB | 18.3 GB | 39.7 GB | 15 s | 8 s |
  | INT8 with prompt rewriting | 19.8 GB | 10.3 GB | 24.8 GB | 20 s | 17 s |
  | INT8 (no rewriting, 8 steps) | 10.5 GB | 6.4 GB | 13.6 GB | 2.8 s | |

  Under a budget of 12,000 MiB it runs as without one. Under 7,000 MiB, what an 8 GB card leaves,
  the upsampler streams its layers from RAM: 6.7 GB of VRAM and 130 s per picture, 125 s of them
  to rewrite. It declares 11.4 GB, 7.0 GB in reduced mode, and 27 GB of RAM, which a machine of
  32 GB just allows.
- Rewriting is slower in INT8 than in BF16 (17 s against 8 s on this card): each generated token
  multiplies a single row, padded to 32 for the INT8 product, through every layer. A weight-only
  INT8 product for a few rows would close that gap; it would be a change of the SDK.
- The rewritten captions match the original's for their first sentences, then drift in wording
  (71 to 75 % of words in sequence alike). The pictures keep the original's subject, style and
  framing; details are drawn differently (17.5 dB of PSNR against the original, 13.4 dB for the
  INT8 version without rewriting).
- An edit ("make the dragon deep blue") went through the INT8 vision layers of the upsampler
  and gave a picture that can hardly be told from the original's. The other tasks that start
  from a picture take the same path and were not run.
- Not run on an RTX 30 or 40, nor on a real 8 GB or 12 GB card. INT8 products run on RTX 30
  cards and newer.
- The repository is gated: the person accepts the licence on Hugging Face before the download,
  as for the other INT8 version.

## Alternatives considered

- **W4A8 now.** See the decision: download saved, not memory, unless every token pays a decode.
- **Quantise the BF16 upsampler on load.** No new file, but the 18.8 GB download stays and the
  machine needs the BF16 weights in RAM while it quantises.
- **Rewrite the prompt with the judge's model in llama.cpp.** Another process and another model
  than the one FLUX 3 was tuned with; its makers allow any LLM with their system prompt, which
  is a larger change of the pipeline.
