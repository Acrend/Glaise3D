---
title: "ADR 0037: Linux packages come first and stay small"
description: Native packages start before 1.0.0, Linux first. A package holds the control plane, the interface and the worker code; engines and models are fetched, never bundled.
sidebar:
  label: "0037 Linux packages"
---

**Status:** Accepted · amended by
[0058](0058-the-desktop-application-is-a-window-around-the-interface.md) · **Date:** 2026-12-06

Supersedes [ADR 0014](0014-desktop-packaging-stays-open.md).

## Context

ADR 0014 deferred every packaging choice until after 1.0.0 and kept three shapes reachable: a
launcher of containers, a native application, a client of a GPU machine. Two things changed.

- The owner wants Glaise3D installable without Docker, and asked for the plan to start.
- The sizes are now measured. The six worker images take about 75 GB, almost none of it ours: in
  the image worker, 4.2 GB of NVIDIA libraries, 1.6 GB of PyTorch and 0.6 GB of Triton for a few
  MB of worker code. The models add about 44 GB, published by their authors under their own
  licences. A GitHub release refuses files above 2 GiB.

The two lines ADR 0014 held still hold: the control plane is one binary with no Python inside,
and it reaches workers only by URL, so it does not care how they are started.

## Decision

- **Linux comes first**, before 1.0.0. Windows and macOS stay open: their tracks are issues
  ([#21](https://github.com/Acrend/Glaise3D/issues/21),
  [#22](https://github.com/Acrend/Glaise3D/issues/22),
  [#27](https://github.com/Acrend/Glaise3D/issues/27),
  [#28](https://github.com/Acrend/Glaise3D/issues/28),
  [#29](https://github.com/Acrend/Glaise3D/issues/29)).
- **A package is small.** It holds the control plane, the interface, the simulated worker, the
  code of the real workers and what installs their environments. It never holds an engine
  (Python, PyTorch, the CUDA libraries, compiled extensions) nor a model: those are fetched on the
  user's machine, engines from the interface as models already are.
- **The binaries are static** (Rust on musl): one file per architecture, `x86_64` and `aarch64`,
  runs on every distribution. Each is built on a runner of its architecture, tried in a bare
  Alpine container, and attached to the release the owner's tag creates.
- **The first form is a `.tar.gz` archive** with a launcher of the demo. The control plane starting
  the real workers itself, and the AppImage, come next, in that order. The Docker path stays the
  documented way to run the real workers until then.

## Consequences

- Every release carries two archives and their checksums beside the images; CI builds and tries
  them on every pull request.
- The control plane will need a second way to start workers (as processes), beside Docker Compose.
  It stays behind one interface, as ADR 0014 asked.
- Engines must become things the interface can list, install and delete; their sizes are counted
  like a model's.
- A first start of the real workers without Docker downloads tens of GB of engines before the
  models. The interface has to show it plainly.

## Alternatives considered

- **Keep waiting for 1.0.0** (ADR 0014). The archive costs little, gives a demo without Docker
  now, and the sizes it was waiting for are known.
- **Bundle the engines in the package.** Tens of GB per release, above the 2 GiB a release file
  may hold, downloaded again for every fix.
- **A launcher of containers.** Still needs Docker on the user's machine, which is what the owner
  wants to remove.
- **Glibc binaries.** Built on a recent Debian, they refuse to start on older distributions;
  static musl binaries have no such floor, and the control plane does no work where musl's
  allocator would show.
