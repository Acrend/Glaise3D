---
title: "ADR 0016: A worker SDK without dependencies"
description: The Python package that implements the worker protocol uses the standard library only, so that it installs into any model environment.
sidebar:
  label: "0016 Worker SDK"
---

**Status:** Accepted · **Date:** 2026-12-04

## Context

Every model worker must speak the worker protocol
([ADR 0006](0006-typed-worker-protocol.md)): eight operations, one job at a time, progress,
cancellation, memory placement. Writing that once, in a shared Python package, is the point of
the protocol.

That package is installed **inside each model's environment**, and those environments are
hostile ground. Research code pins exact versions of PyTorch and of whatever it imports; two
workers of the prototype could not share an environment, and one of them runs its tasks inside
the Python that ships with Blender, where installing packages is awkward. The prototype's worker
base depended on FastAPI, pydantic and uvicorn, and each of them is a version that some model
repository will one day refuse.

## Decision

- The worker SDK (`workers/sdk`, package `glaise_worker`) depends on **the Python standard
  library only**. Its HTTP server is `http.server`, its data shapes are dataclasses.
- It supports **Python 3.10 and later**, the oldest version the model environments we know of
  still use, and is tested on that version and on the newest one.
- The protocol shapes are **generated** from `protocol/worker-v1.openapi.json` as plain typed
  code and committed. The generator and the test tools (pytest, a JSON Schema validator, ruff)
  are development dependencies: they never reach a worker's environment.
- A worker author writes task handlers and three memory operations (`load`, `park`, `unload`).
  Everything else belongs to the SDK: the server, the job life cycle, progress and
  cancellation, parameter checking, error codes, measurement, and returning memory to the
  system after each job.
- Conformance is proved the same way for every worker: a contract test suite checks each
  answer against the committed protocol document.

## Consequences

- The SDK installs anywhere with `pip install`, whatever else is pinned there, and can be
  vendored as a folder when even that is impractical.
- A threaded standard-library server is slow by web standards. It serves one control plane
  polling twice a second: speed is irrelevant, and predictability is not.
- We write and own a small amount of code that a framework would have given us: routing for
  eight paths, and a parameter checker for the few types task parameters use.
- Task parameters are limited to what that checker understands (text, numbers, booleans,
  choices, optional values, lists of those). A task that needs more describes it in a new
  record first.

## Alternatives considered

- **FastAPI and pydantic, as in the prototype.** Less code for us, but two libraries with
  breaking major versions inside every model environment.
- **A sidecar process in Rust in front of each worker**, speaking the protocol and driving the
  Python code through a pipe. No Python dependency at all, but one more process and one more
  private protocol per worker, for a problem the standard library already solves.
- **gRPC.** Rejected with the protocol itself, for the same reason: a toolchain in every
  environment.
