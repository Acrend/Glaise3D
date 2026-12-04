---
title: "ADR 0005: Rust control plane, Python model plane"
description: Everything that does not need a model is written in Rust; inference and model-side processing stay in Python workers.
sidebar:
  label: "0005 Rust and Python"
---

**Status:** Proposed · **Date:** 2026-12-04

## Context

The prototype's gateway is one 2,365-line Python file that serves the interface, holds the job
queue and the library, and arbitrates memory between workers. The maintainers want as much of the
backend as possible in Rust. The long-term goal is an installable application on three operating
systems. The models, however, exist only in Python: PyTorch, Diffusers, research repositories with
custom CUDA operators, Blender as a module.

## Decision

Split the backend along one rule:

> If it needs a model, a GPU tensor or Blender, it lives in a Python worker. Everything else lives
> in the Rust control plane.

- The **control plane** is a Rust workspace producing one binary, `glaise`: HTTP API, event
  stream, job queue and scheduler, resource manager, library, model registry and downloads,
  command line. Proposed foundations: `tokio`, `axum`, `serde`, SQLite; versions are pinned when
  the first crate lands.
- The **model plane** stays in Python: one container per model family, each implementing the
  [worker protocol](0006-typed-worker-protocol.md) through a shared SDK.
- **Post-processing stays where the data is.** Mesh cleaning, texture baking and similar steps
  remain in the worker that produced the mesh. A step moves to Rust only when a
  [measurement](../architecture/performance.md) shows that it dominates and that a port would help.

## Consequences

- One static binary: a gateway image of a few megabytes, instant start, and a natural core for a
  desktop shell ([ADR 0014](0014-desktop-packaging-stays-open.md)).
- The scheduler and the resource manager become typed, unit-testable state machines instead of
  code interleaved with HTTP handlers.
- Two languages meet at a boundary, so the contract between them must be generated, not retyped
  ([ADR 0006](0006-typed-worker-protocol.md)).
- The prototype's gateway does some image and geometry work itself (thumbnails, crops, placing
  pieces). Each such helper must be listed, then either rewritten in Rust or moved into a worker.
  This inventory is the first task of version 0.1.0.
- Contributors to the control plane need Rust. Worker authors do not.

## Alternatives considered

- **Keep Python and refactor the gateway.** The fastest way to parity and the lowest risk. It
  does not give a self-contained binary and leaves the packaging goal harder.
- **Rust for inference too** (candle, burn, ONNX Runtime). Not feasible: the models depend on
  PyTorch and on custom CUDA extensions that have no Rust counterpart.
- **Go for the control plane.** Comparable benefits for a server, but the maintainers asked for
  Rust and the desktop-shell ecosystem that fits this project is Rust-based.
