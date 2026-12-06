---
title: "ADR 0006: A typed worker protocol"
description: The contract between the control plane and the workers is defined once, versioned, and turned into code for each language.
sidebar:
  label: "0006 Worker protocol"
---

**Status:** Accepted · **Date:** 2026-12-04

## Context

In the prototype the gateway and the workers exchange untyped dictionaries. A renamed field is
found at run time, on a GPU, minutes into a job. With a Rust control plane and Python workers
([ADR 0005](0005-rust-control-plane-python-model-plane.md)) the same shapes would be written twice
by hand, and a third time for the interface.

The prototype's contract itself is sound and stays: seven operations (`status`, `run`, `cancel`,
`load`, `park`, `unload`, `config`), one job at a time per worker, progress as stage, step and
fraction, errors as a code and a message.

## Decision

- **HTTP and JSON**, as today. Paths are versioned (`/v1/...`); the gateway refuses a worker whose
  major version it does not know.
- **Types are defined once**, in the Rust crate `glaise-protocol`. JSON Schema and OpenAPI
  documents are generated from them and **committed** under `protocol/`.
- **Other languages are generated** from those documents: Python models for the worker SDK, a
  TypeScript client for the interface. CI fails if generated files are out of date.
- **Workers describe themselves.** A manifest lists the tasks a worker offers, the schema of each
  task's parameters and results, its models and its memory needs.
- **The mock worker is the reference implementation.** Contract tests run the gateway and the SDK
  against it on every pull request.

### Model choice in version 1.3

A task keeps its default model and can advertise several supported IDs. The job parameters
carry the choice so that reusing a job's settings also reuses its model. The control plane
validates the choice against the worker's manifest and sends it in the optional run field.
This keeps the job storage format and the version 1.2 worker contract compatible.

## Consequences

- A breaking change to the contract shows up as a failing build and as a diff in `protocol/`
  that reviewers can read.
- Adding a task is: define its types, regenerate, implement the handler.
- The resource manager can plan memory from manifests instead of hard-coded numbers.

## Alternatives considered

- **gRPC and Protocol Buffers.** Strong typing and streaming, but one more toolchain inside every
  research environment, and requests that cannot be replayed with `curl`.
- **A hand-written OpenAPI file as the source.** Neutral, but tedious, and it drifts from code.
- **Keep untyped dictionaries.** No cost today, the current cost for ever.
