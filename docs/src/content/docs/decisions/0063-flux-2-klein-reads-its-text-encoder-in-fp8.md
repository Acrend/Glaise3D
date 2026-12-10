---
title: "ADR 0063: FLUX.2 klein 4B reads its text encoder in FP8 from unsloth's file"
description: A version of FLUX.2 klein 4B pairs the Q8_0 transformer with the FP8 text encoder that unsloth publishes, kept in FP8 in memory and cut to the layers the pipeline reads, so that it takes turns in 5 GB of VRAM and fits an 8 GB card.
sidebar:
  label: "0063 FLUX.2 klein FP8 encoder"
---

**Status:** Proposed · measured on an RTX 5090 only · **Date:** 2026-12-10

## Context

The lighter versions of FLUX.2 klein 4B quantised the transformer and kept the original BF16 text
encoder, Qwen3 4B: 7.7 GB of weights, more than the transformer of Q8_0 (4.1 GB) or Q4_K_M
(2.4 GB). When their components take turns on the GPU the encoder sets the peak, 8.0 GB for both,
so neither fits the 7 GB that an 8 GB card leaves. NF4 fits, and its pictures drift the furthest
from the original's.

Two quantised files of that encoder are published, both under Apache-2.0 like the original:

- `unsloth/FLUX.2-klein-4B-FP8`, `FLUX.2-klein-4B-text_encoder-FP8.safetensors` (5.19 GB): the
  weights of the linear layers cast to FP8 E4M3 without a scale, the rest in BF16, named as
  transformers names them. Each weight lands within 3.0 % of the original (relative error of the
  matrix, three layers measured).
- `Comfy-Org/Flux-2-Klein-4B`, `qwen_3_4b_fp4_flux2.safetensors` (3.85 GB): ComfyUI's mixed format,
  146 layers in NVFP4 (two 4-bit values per byte, FP8 scales per block of 16 in cuBLAS's tiled
  layout, one FP32 scale per tensor), 96 in FP8 with one scale, 10 in BF16. Read back, its NVFP4
  layers are within 9.5 % of the original, its FP8 ones within 2.7 %; one FP8 layer the pipeline
  never reads (layer 35) is 74 % off.

Neither format needs particular hardware when the weights are cast back to BF16 before each
product: products in FP8 need an RTX 40 or newer, products in NVFP4 an RTX 50. The application
targets the RTX 30 too ([ADR 0015](0015-hardware-targets-and-memory-tiers.md)), and the encoder
runs once per picture, so casting costs little.

## Decision

- **A version `flux-2-klein-4b-q8_0-fp8`** pairs the Q8_0 GGUF transformer the Q8_0 version
  already downloads with unsloth's FP8 encoder. From the original repository it reads only the
  configurations, the tokenizer and the VAE. unsloth's repository is pinned to the revision the
  loader was written for.
- **The image worker reads the file itself** (`glaise_image.fp8`): the encoder is built empty,
  each FP8 weight becomes a buffer of its linear layer, whose `forward` casts it to the type of
  its input. The weights stay in FP8 in memory, and the buffers follow `module.to(...)` and the
  offload hooks, as the INT8 layers of [ADR 0035](0035-int8-convrot-weights-without-comfyui.md) do.
  The worker counts buffers with parameters when it decides where a pipeline goes.
- **Only the layers the pipeline reads are built.** `Flux2KleinPipeline` reads the hidden states
  after layers 9, 18 and 27 of the 36; the encoder keeps 28, one more than the deepest read,
  because transformers puts the final normalisation into the last hidden state it returns. The
  output head is tied to the embedding table, as in Qwen3 4B. The encoder takes 3.4 GB on the GPU
  instead of 7.7 GB.
- **unsloth's FP8 file rather than Comfy-Org's FP4 one**: a third of the error per weight for
  1.3 GB more on disk, the same reach in hardware, and no tiled scales to unpack.
- **Q8_0 rather than Q4_K_M with it.** Both were run with the FP8 encoder; Q4_K_M saves 1.6 GB of
  download and 1.3 GB of VRAM taking turns, and its pictures drift further from the original's.
  Neither goes on a 12 GB card whole (the detected budget there is 10.8 GB).

## Consequences

- Measured on 10 December 2026 on the RTX 5090, six pictures at 1024 by 1024 (three prompts, two
  seeds), in the worker process: whole on the GPU, 10.6 GB of VRAM at the peak, 9.0 GB of RAM,
  1.25 s per picture; taking turns under a budget of 7000 MiB, 5.0 GB, 10.7 GB of RAM, 3.7 s.
  The version declares 11.7 GB whole and 5.5 GB taking turns.
- The download is 9.2 GB (9226 MiB) instead of 15.2 GB for the original and 12.0 GB for Q8_0;
  it shares the transformer with Q8_0, so beside it only the 5.2 GB encoder is new.
- The pictures keep the subject, the framing and the light of the original's for the same prompt
  and seed, and some details are drawn differently (24.8 dB of PSNR against the original, where
  Q8_0 alone gives 36.9 dB and NF4 20.7 dB). The hidden states the pipeline reads stay within
  1.6 to 1.9 % of the BF16 encoder's (cosine 0.9999).
- Not run on an RTX 30 or 40, nor on a real 8 GB card: that the cast works there is a property
  of PyTorch, not a measurement.
- The original and its other versions still run all 36 layers of their encoder, 8 of them for
  nothing. Cutting them there is a separate change.

## Alternatives considered

- **Comfy-Org's FP4 encoder.** Smaller, and three times further from the original per weight in
  its NVFP4 layers; native NVFP4 products would reach RTX 50 cards only.
- **A GGUF file of Qwen3 4B.** transformers turns GGUF weights back into BF16 when it loads them:
  it saves download, not memory.
- **Quantising the original encoder on load, as NF4 does.** No new file, and bitsandbytes 4-bit
  drifts the most of all the versions measured.
- **Products in FP8 (`torch._scaled_mm`).** Faster on an RTX 40 or 50, unavailable on an RTX 30,
  and the encoder runs once per picture.
