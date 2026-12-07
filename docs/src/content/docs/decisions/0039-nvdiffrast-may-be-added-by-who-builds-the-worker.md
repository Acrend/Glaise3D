---
title: "ADR 0039: nvdiffrast may be added by whoever builds the shape worker, and a request chooses it"
description: The published images stay free of nvdiffrast; a build argument adds it to a shape worker built from the sources, the worker then offers it as a second rasteriser, chosen per request and counted in the licence of the result.
sidebar:
  label: "0039 nvdiffrast on request"
---

**Status:** Accepted · amends [0017](0017-shape-worker-of-free-software.md) · **Date:** 2026-12-06

## Context

[ADR 0017](0017-shape-worker-of-free-software.md) replaced nvdiffrast, whose licence allows
research and evaluation only, by a rasteriser written with PyTorch, and rejected "nvdiffrast
behind a switch" for two reasons: the default chain had to stay free, and one path is simpler to
maintain than two. The prototype let the user choose the rasteriser, and the owner asked for
that choice back: nvdiffrast is the reference TRELLIS.2 was written against, and a person who
works for themselves may want it.

Since then [ADR 0029](0029-a-task-runs-with-one-of-several-models.md) made "one of several,
chosen per request, each with its licence" an ordinary thing here: the cut-out model is chosen
that way ([ADR 0030](0030-shape-cutout-choice.md)), and the licence of a result is the
strictest one of its line.

## Decision

1. **Nothing changes in what is published.** The images of a release are built without
   nvdiffrast, and the default rasteriser stays the worker's own.
2. **A build argument adds it.** `GLAISE_NVDIFFRAST=1` in the environment of `task up:gpu`
   (the argument `WITH_NVDIFFRAST` of `docker/workers/shape.Dockerfile`) compiles the pinned
   release of nvdiffrast as a wheel, beside the other extensions, and installs it in the image
   built on that machine. Building it is accepting its licence for that machine.
3. **The worker says what it has.** The shape worker lists its rasterisers as models of the role
   `rasteriser`: its own always, nvdiffrast only when it can be imported. `shape.generate` and
   `shape.export` take a `rasteriser` parameter whose allowed values are the same list, so an
   image without nvdiffrast does not offer it and refuses it.
4. **One adapter, no second export.** `glaise_shape/nvdiff.py` answers the three questions of
   `rasterise.py` (texels of a UV layout, pixels of a view, a silhouette) with nvdiffrast, in
   the same conventions. Everything above the rasteriser is the same code: the baking, the
   projection of the source picture, the search of the hidden walls, the review boards.
5. **The licence follows.** nvdiffrast is declared with its licence and "commercial use
   forbidden"; the interface counts the rasteriser a job names among the models of its line, so
   a file drawn with it is shown as not usable commercially, and so is what is made from it.

## Consequences

- The default chain and the published images keep the property ADR 0017 wanted.
- Two paths exist where nvdiffrast is installed. They share everything but one small module,
  and the unit tests run the adapter against a stand-in of nvdiffrast; only a GPU run checks
  the real one.
- What nvdiffrast changes, measured, is on the [hardware](../guide/hardware.md) page.
- An image built with the argument must not be published: the Taskfile and the release
  workflow never set it.

## Alternatives considered

- **Ship nvdiffrast in the published image and ask at the first use**, as for a model that
  forbids commercial use. Its licence allows redistribution, but the image would then no longer
  be "everything here may be used commercially", which installers and companies rely on.
- **Install it at run time, when the user agrees.** It is compiled against CUDA and PyTorch: the
  run image has no compiler toolchain for that, on purpose.
- **Keep one rasteriser** (ADR 0017 as it was). It refuses a choice the prototype had and the
  owner asked for.
