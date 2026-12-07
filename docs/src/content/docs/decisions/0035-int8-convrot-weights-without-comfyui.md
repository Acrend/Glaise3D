---
title: "ADR 0035: INT8 ConvRot weights are read by the workers, without ComfyUI"
description: FLUX 3 Klein and TRELLIS.2 get INT8 versions read from the files their makers publish for ComfyUI, so that the 8 GB card workflow fits 8 GB of VRAM and 32 GB of RAM.
sidebar:
  label: "0035 INT8 ConvRot weights"
---

**Status:** Accepted · measured on an 8 GB laptop card
([issue #30](https://github.com/Acrend/Glaise3D/issues/30)) · **Date:** 2026-12-06

## Context

The Models window offers an **8 GB card** workflow, but none of its models fitted such a
machine. FLUX 3 Klein declared 20 GB of VRAM and up to 43 GB of RAM, because it loads an 18.8 GB
prompt upsampler and a BF16 text encoder. TRELLIS.2 fitted the VRAM of a small card in its
reduced mode, and still asked for 37.5 GB of RAM.

Another local tool ran both models on a laptop with an RTX 5060 of 8 GB and 32 GB of RAM, through
ComfyUI, with the INT8 ConvRot files that Black Forest Labs (`flux-3-image-klein-comfy`) and
Comfy-Org (`TRELLIS.2`) publish, and without the prompt upsampler. Glaise3D does not depend on
ComfyUI ([ADR 0005](0005-rust-control-plane-python-model-plane.md): one Python environment per
worker, upstream code driven directly).

The format is small. Each quantised linear layer is an INT8 weight, one F32 scale per row, and a
JSON note (`int8_tensorwise`, `convrot`, group of 256). The weight was multiplied, group of 256
input columns by group, by a normalised regular Hadamard matrix before it was quantised; that
matrix is symmetric and orthogonal, so applying it again gives the original weight back. The
reference implementation is the Apache-2.0 `comfy-kitchen` package.

## Decision

- **The SDK reads the format** (`glaise_worker.int8_convrot`), with torch imported only by the
  functions that need it, like `torch_memory`. A quantised layer keeps its class (`nn.Linear` or
  a subclass such as TRELLIS.2's sparse linear layers) and gains a `weight` property that rebuilds
  the BF16 weight at each use, one layer at a time. The INT8 tensors are buffers, so they follow
  `module.to(...)` and the existing offload hooks.
- **A stage that does not fit streams its layers.** The image worker gives each stage of FLUX 3 its
  turn on the GPU; the INT8 layers beyond what fits stay in RAM and are copied to the GPU as they
  run. Slower, and it lets the transformer (5.4 GiB of INT8) run on a card of 8 GB.
- **FLUX 3 Klein INT8** (`flux-3-klein-int8`) takes its transformer and its Qwen3-VL encoder from the
  INT8 files, and only the configurations, the tokenizer and the VAE from the diffusers repository.
  It runs **without the prompt upsampler**: the prompt is encoded as written. The fused `qkv`
  layers of the file are split by rows, which is exact since scales are per row and the rotation
  mixes columns only; the other names go through diffusers' own conversion of the original keys.
- **TRELLIS.2 INT8** (`trellis-2-4b-int8`) builds each flow from TRELLIS.2's configuration and fills
  it from Comfy-Org's file, whose names are TRELLIS.2's. That file has no texture flow for the 512
  grid, and an 8 GB card runs out of VRAM on a 1536 grid, so this version **works at 1024**.
  The shape and texture decoders use PyTorch layer normalization on the input tensor's dtype
  after each sparse subdivision. PyTorch accumulates the statistics in FP32 while avoiding the
  full FP32 activation tensors that can exhaust VRAM at this stage. The decoders also evaluate
  their feed-forward layers in batches of voxels, since those layers operate on each voxel
  independently. Final normalization and projection run in batches at the original precision.
  The subdivision blocks broadcast the skip channels into the convolution output in place.
  Freezing the decoder weights keeps FlexGEMM from allocating indices for backpropagation.
  These bounds apply during generation and when decoding a saved latent for export.
  The INT8 exports cap surface reconstruction at 384, keeping the 1024 sampling and material
  volume for colour and texture.
- **The 8 GB card workflow picks these two versions.** It used FLUX.2 klein 4B in NF4 for the image
  and the BF16 TRELLIS.2.

## Consequences

- No new Python dependency: torch, safetensors, diffusers and transformers are already there.
  The images download about 10.5 GB and 8.3 GB for the two versions, instead of 37 GB and 15.7 GB.
- `task test:gpu:tiers` measured both on an RTX 5060 Laptop with 8 GB, WSL 2 given 28 GB, as
  [ADR 0015](0015-hardware-targets-and-memory-tiers.md) requires: pictures peak at about 5 GB of
  VRAM and 16 to 17 GB of RAM, 3D models at 5.1 GB and 21 GB. Two pictures out of four peaked
  at 22 and 25 GB of RAM, unexplained yet. A picture takes about 2.5 minutes once loaded, a
  1024 model about 4.5 minutes.
- Pictures from the INT8 version differ from the BF16 ones: the weights are rounded, and the prompt
  is not rewritten. Layout boxes, which only the upsampler reads, have no effect there.
- The weights are rebuilt at each use: each step costs a little more compute than in BF16.
- On Windows, the GPU stack runs in WSL 2, whose virtual machine gets half the RAM by default;
  32 GB of RAM give it 16 GB unless `.wslconfig` raises that limit.

## Alternatives considered

- **Run ComfyUI as a worker.** It would read these files as they are, and bring a second
  application, its own model manager and its node graphs into the image worker.
- **Depend on `comfy-kitchen`.** Its fast INT8 kernels would make each step quicker. Its wheels are
  built for specific CUDA and Python versions, and the unfused path needs a few lines only. It
  can still come later, behind the same `int8_convrot` functions.
- **Quantise the BF16 weights on load** (bitsandbytes, as FLUX.2 NF4 does). It needs the BF16
  files on disk and in RAM first, which is what a 32 GB machine cannot hold.
