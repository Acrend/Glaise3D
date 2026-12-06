---
title: "ADR 0017: A shape worker made of free software only"
description: The 3D worker runs TRELLIS.2 without nvdiffrast, xformers or RMBG-2.0 - its own texture rasteriser, PyTorch's attention and a free cut-out model replace them.
sidebar:
  label: "0017 Shape worker"
---

**Status:** Accepted · amended by [0030](0030-shape-cutout-choice.md) and
[0039](0039-nvdiffrast-may-be-added-by-who-builds-the-worker.md) · **Date:** 2026-12-05

## Context

TRELLIS.2 (MIT) is the model that turns a picture into a 3D model. Run as its authors publish it,
it brings three things that do not fit this project:

- **nvdiffrast**, used by its export to paint textures. Its licence allows research and
  evaluation only. The prototype's licence review concluded that no default export was
  commercially usable because of it, and [ADR 0010](0010-gpu-images-built-once.md) forbids
  publishing an image that contains it.
- **xformers or flash-attn**, for attention over its sparse tensors. Both are compiled against one
  PyTorch version and a set of GPU generations. The prototype had to patch xformers to start on an
  RTX 50, and building flash-attn took seven minutes
  ([images and build times](../architecture/images-and-builds.md)).
- **RMBG-2.0**, its default cut-out model: non-commercial, and only given to accounts that asked.

The prototype had already offered a free alternative to the first and the third, as options. Its
measurements are in the [origins report](../history/origins.md): textures baked with an in-house
rasteriser differed from nvdiffrast's on 0.17 to 0.39 % of texels. It recorded no comparison for
BiRefNet, its free cut-out model, so that replacement is a choice of licence, to be measured.

## Decision

The shape worker ships none of the three.

1. **Textures are baked by a rasteriser written with PyTorch**, in the worker
   (`workers/shape/src/glaise_shape/rasterise.py`). Baking only needs, for each texel of a UV
   layout, the triangle that covers it: no camera, no depth, no gradient. That is a small,
   testable function, and it runs on the CPU in the unit tests. The export itself (clean-up,
   UV layout, baking, GLB file) is the worker's own code on top of CuMesh and FlexGEMM, both MIT.
   TRELLIS.2's `o_voxel.postprocess` module, the one that imports nvdiffrast, is removed from the
   image at build time.
2. **Sparse attention goes through PyTorch's `scaled_dot_product_attention`.** The compiled
   libraries exist to attend over a batch of sequences of different lengths. This worker
   generates one model at a time and TRELLIS.2 runs its guided and unguided predictions as two
   calls, so each batch holds one sequence and the plain function computes the same thing. The
   worker installs it in place of TRELLIS.2's function when it loads the model.
3. **The cut-out model is BiRefNet** (MIT), pinned to a revision because its repository holds code
   that is executed.

Each replacement lives in the worker's package, not in a patch of TRELLIS.2's sources, so that it
is read, reviewed and tested like the rest of the code.

## Consequences

- Everything in the image may be used commercially and redistributed, so the image can be
  published. Three extensions are compiled instead of six, and none of them depends on a
  third-party attention library: the build is shorter and the same binary serves RTX 30, 40 and
  50.
- **One condition remains, and it is not ours to remove:** TRELLIS.2 reads the picture with
  DINOv3, which Meta distributes under its own licence to accounts that accepted it. The model is
  therefore reported as "commercial use under conditions", and a new user needs a Hugging Face
  token for that one download.
- Code that upstream maintains is now ours to maintain: about 200 lines of rasteriser and
  attention, and the export. Each pin of TRELLIS.2 must be checked against them; the attention
  replacement fails loudly if upstream renames what it replaces.
- The prototype's other uses of a rasteriser (removing hidden walls, projecting the source
  picture onto the texture) need a camera and a depth test, which this rasteriser does not have.
  They are ported later, on their own.
- If TRELLIS.2 ever batches several sequences, the attention still works but attends them one
  after the other.

## Alternatives considered

- **Keep nvdiffrast behind a switch.** The prototype did. The default chain then stays
  non-commercial, the image cannot be published, and two code paths must be tested.
- **An OpenGL rasteriser (moderngl), as in the prototype.** It works, but needs an OpenGL context
  in the container, copies the mesh to the CPU for each draw (93 s against 47 s per export in the
  prototype), and cannot run in the unit tests.
- **Ship xformers.** Pins the PyTorch version of the whole image to what xformers supports, and
  needs a patch for each new GPU generation.
