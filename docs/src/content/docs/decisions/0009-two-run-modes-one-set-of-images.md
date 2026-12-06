---
title: "ADR 0009: Two run modes, one set of images"
description: Developers keep the Task, Compose and Playwright workflow; users get a plain docker compose up; both run the same images.
sidebar:
  label: "0009 Run modes"
---

**Status:** Accepted · amended on 2026-12-06 (note below) · **Date:** 2026-12-04

## Context

The prototype is started through a Taskfile that only its author uses. The maintainers want to
keep that workflow, and want anyone else to be able to run the application with Docker alone.

## Decision

- **`compose.yaml` is the user's file.** It is complete on its own, references published images by
  release version, mounts no source code, and needs no other tool.
- **`compose.dev.yaml` is layered on top** for developers: source mounts, mock workers, test and
  tool containers. It never duplicates a service definition.
- **`Taskfile.yml` is the developer entry point** and the only place where developer commands are
  defined. CI calls it ([ADR 0012](0012-ci-runs-the-taskfile.md)).
- **Every tool runs in a container**, as the calling user. The host needs Docker and Task only.
- **A demo variant** runs the interface against mock workers on a machine without a GPU.

Details are on the [run modes](../architecture/run-modes.md) page.

## Consequences

- What developers test is what users run: same images, different mounts.
- User mode depends on published images ([ADR 0010](0010-gpu-images-built-once.md)). Until they
  exist, users build locally with `docker compose build`.
- Developer mode on Windows goes through WSL 2.

## Alternatives considered

- **A Makefile or shell scripts.** Task is already in use, is one static binary, and reads well.
- **One Compose file with profiles for everything.** It would expose developer services to users
  and make the user's file harder to read.

## Amendment (2026-12-06)

The mechanics were built differently from the first two points of the decision above. The [run
modes](../architecture/run-modes.md) page describes what exists.

- **`compose.yaml` pulls `latest` by default**, the newest plain release, and `GLAISE_VERSION` names
  another one. It does not carry a release number itself.

- **Builds from the sources are two overlays**, `compose.build.yaml` and `compose.gpu.build.yaml`,
  on top of `compose.yaml` and `compose.gpu.yaml`. The Taskfile uses them.

- **`compose.dev.yaml` is a Compose project of its own** (`glaise3d-dev`), which holds the tool
  containers only: toolchains, linters, the documentation site, the browser tests. It is not layered
  on `compose.yaml` and mounts no source into the application.
