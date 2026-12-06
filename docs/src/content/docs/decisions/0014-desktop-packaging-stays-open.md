---
title: "ADR 0014: Desktop packaging stays open"
description: Installable packages for Linux, Windows and macOS are a goal after 1.0; their form is not chosen yet, and the architecture keeps three options reachable.
sidebar:
  label: "0014 Desktop packaging"
---

**Status:** Superseded by [0037](0037-linux-packages-come-first-and-stay-small.md) · **Date:** 2026-12-04

## Context

The final objective is a package that installs on Linux, Windows and macOS. Three shapes are
possible: a launcher that drives Docker, a native application with managed Python environments, or
a client of another machine that has the GPU. Each has a different cost, and macOS has no CUDA.
Choosing now would be guessing.

## Decision

Do not choose before 1.0.0. Until then, keep all three reachable by holding two lines:

- The control plane is a single binary with no Python inside
  ([ADR 0005](0005-rust-control-plane-python-model-plane.md)).
- The control plane reaches workers only through the network protocol
  ([ADR 0006](0006-typed-worker-protocol.md)), and the way a worker is started sits behind one
  interface. Version 1.0 implements one variant: workers started by Docker Compose.

## Consequences

- No packaging work is done before 1.0.0, and none is ruled out.
- A change that would tie the gateway to Docker, or make it import Python, needs a new record.
- When the time comes, a Rust-based desktop shell can embed the gateway directly.

## Alternatives considered

- **Choose the launcher now.** The cheapest to build, but it would decide that end users must
  install Docker, before anyone has tried the application outside its authors' machines.
