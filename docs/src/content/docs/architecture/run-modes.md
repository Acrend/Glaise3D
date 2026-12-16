---
title: Run modes
description: One set of images, two ways to run them - the developer workflow and a plain docker compose up - and the Linux archive and desktop application that run the workers without Docker.
sidebar:
  order: 3
---

Glaise3D has two audiences with different needs. Both run the same images.

| | Developer mode | User mode |
| --- | --- | --- |
| For | Maintainers, contributors, coding agents | Anyone who wants to use the application |
| Needs | Docker with Compose 2.24.4 or newer, [Task](https://taskfile.dev) | Docker with Compose 2.24.4 or newer, an NVIDIA GPU with the NVIDIA Container Toolkit |
| Start | `task up` | `docker compose up` |
| Images | Built locally from the sources, layers cached | Pulled prebuilt from the registry |
| Source code | Built into local images; only the interface reloads on an edit (`task ui:dev`) | Baked into the images |
| Extras | Mock workers, Playwright, screenshots, linters | None |
| Files | `Taskfile.yml`, `compose.yaml`, the build overlays and `compose.dev.yaml` | `compose.yaml` (and `compose.gpu.yaml`) and an optional `.env` |

> [!NOTE]
> Six real workers exist: with an NVIDIA GPU, `task up:gpu` (the `compose.gpu.yaml` overlay)
> replaces the simulated workers by FLUX.2 klein 4B for images, TRELLIS.2 for 3D models, a
> vision model for reviews, SkinTokens for rigs, UniMate for animations (downloaded only
> when the user agrees) and the assembly of pieces, which needs no model and no GPU. Otherwise
> both modes start the **demo**: the real control plane and interface with simulated workers, so
> no GPU is needed. On Linux the same workers also run without Docker
> ([The real workers without Docker](#the-real-workers-without-docker)). `task up` builds the
> image from the sources and serves it on <http://localhost:7900>; `task ui:dev` adds the
> interface with hot reload on port 7920. Rust sources are not mounted yet: run `task up` again
> after changing them (dependencies stay compiled in a build cache). The released images are
> published by the release workflow (see [Where the images come from](#where-the-images-come-from));
> installing from them is new and little tested.

## Developer mode

The prototype's workflow is kept as it is, because it works:

- **Nothing is installed on the host.** Every tool, from Node.js to the browsers used in tests,
  runs in a container that executes as your user, so files it writes belong to you.
- **One entry point.** `task` lists everything. `task ci` runs what CI runs.
- **Simulation first.** The interface is developed and tested against mock workers. A GPU is only
  needed to work on a worker itself.
- **Screenshots are evidence.** Browser tests save named screenshots under `data/shots/`; CI
  uploads them with every run.

`compose.dev.yaml` holds what only developers need: the tool containers behind the Taskfile and
their test profiles. It is a Compose project of its own, not a variant of `compose.yaml`: the
builds from the sources are two overlays on the users' files, `compose.build.yaml` and
`compose.gpu.build.yaml`.

## User mode

`compose.yaml` must be enough on its own:

```sh
curl -O https://raw.githubusercontent.com/Acrend/Glaise3D/main/compose.yaml
docker compose up
```

- Images come from the GitHub Container Registry: the newest release by default, or the one
  `GLAISE_VERSION` names.
- Model weights download on first use into the `models` volume, or into the folder
  `GLAISE_MODELS_DIR` names, with progress in the interface.
- A demo variant starts the interface with mock workers on a machine without a GPU.
- The application listens on `localhost` only. Remote access is an explicit, documented opt-in
  (see below).

Building locally stays possible for people who prefer not to pull images, and that build does not
need the developer tooling (see the next section).

### Four compose files

`compose.yaml` and `compose.gpu.yaml` say what runs: released images, no `build:`. Two overlays
say how to build the same images from the sources, and nothing else:

| File | What it holds |
| --- | --- |
| `compose.yaml` | The demo: the application image, pulled, and the simulated workers |
| `compose.gpu.yaml` | Overlay: the real workers, pulled, with the GPU, the models volume and the tmpfs they need |
| `compose.build.yaml` | Overlay: builds the application image, named `glaise3d:local` |
| `compose.gpu.build.yaml` | Overlay: builds the six worker images, named `glaise3d-worker-<name>:local` |

```sh
docker compose up                                                        # released demo
docker compose -f compose.yaml -f compose.gpu.yaml up                    # released, real workers
docker compose -f compose.yaml -f compose.build.yaml up --build          # demo from the sources
docker compose -f compose.yaml -f compose.build.yaml -f compose.gpu.yaml \
  -f compose.gpu.build.yaml up --build                                   # real workers, sources
```

A local build never takes the name of a released image, so the two do not shadow each other in the
local cache. The Taskfile builds from the sources (`task up`, `task up:gpu`, `task test:app`);
`task up:release` and `task up:release:gpu` start the released images instead. `task down` stops
either variant.

Two settings choose the release: `GLAISE_VERSION` (`latest` by default, or a release such as
`1.2.3`) and `GLAISE_REGISTRY` (`ghcr.io/acrend` by default, for a mirror). To upgrade, pull the
newer images or set a newer `GLAISE_VERSION`, and run `docker compose up` again, each time with
the same files (`-f compose.yaml -f compose.gpu.yaml` for the real workers): the data and models
volumes are kept, and the library is copied before it is brought forward
([Upgrading](../guide/upgrading.md)).

`latest` follows the plain releases only (`1.2.3`). A pre-release such as `1.0.0-rc.1` is
published under its own version and nothing else, so it must be named:
`GLAISE_VERSION=1.0.0-rc.1 docker compose up`.

### Where the images come from

When the owner pushes a release tag, the `Release` workflow calls the reusable `Images`
workflow, which builds seven images from the tagged commit and pushes them to the GitHub
Container Registry: `ghcr.io/acrend/glaise3d` (control plane, interface and simulated workers)
and `ghcr.io/acrend/glaise3d-worker-<name>` for the image, shape, judge, rig, animation and
assembly workers. A plain release is tagged `X.Y.Z`, `X.Y` and `latest`; a pre-release only
with its own version. The `Images` workflow can also be
run by hand from the Actions tab with a tag, to publish the images of an existing release again.

### Opening it to another machine

To use the application from a phone or a laptop while the GPU machine sits in another room, set
two settings in the `.env` file beside `compose.yaml`:

```sh
GLAISE_BIND=0.0.0.0
GLAISE_ACCESS_TOKEN=paste-the-token-here
```

`GLAISE_BIND` is the address of this machine the port is opened on: `0.0.0.0` for every network
it is on, or one address of it. `GLAISE_ACCESS_TOKEN` is a token you choose, sixteen characters at
least; `openssl rand -hex 24` makes a good one. Then open `http://<this machine>:7900` on the
other device and give the token once: the browser keeps a session for thirty days, until the
control plane restarts, or until "Lock this browser" in the menu of the palette ends it.

The control plane refuses to start when `GLAISE_BIND` is not a loopback address and no token is
set, or when the token is too short, and says why
([ADR 0027](../decisions/0027-one-token-opens-the-application-to-another-machine.md)).

> [!CAUTION]
> Plain HTTP is not encrypted: the token and the session travel in clear text. That is
> acceptable on a home network you trust, and nowhere else. To reach the application from the
> internet or from a network you do not control, put something that encrypts in front of it: a
> VPN such as WireGuard or Tailscale (keep `GLAISE_BIND` on the address of the VPN), or a reverse
> proxy with TLS that sets `X-Forwarded-Proto: https`, so the session cookie is marked `Secure`.
> The proxy must pass on the `Host` header the browser sent (Caddy and Traefik do; with nginx,
> `proxy_set_header Host $host;`): the control plane refuses a write whose `Origin` names
> another host.
> Behind a proxy every client shows the address of the proxy: five wrong tokens then keep
> everyone who is not yet in waiting for up to ten minutes.

### Bringing a library of the prototype

Set `GLAISE_PROTOTYPE_LIBRARY` to the folder of a prototype (its checkout, its data directory or
its `items` folder) before starting: the folder is mounted read-only and the library of the
interface offers to import it. Files are copied into the data volume, on a file system that
shares blocks between copies when it can. On a system with SELinux in enforcing mode the
container cannot read a folder of your home as it is: either label the folder for containers
(`chcon -Rt container_file_t`), or start the control plane with labels turned off for it
(`security_opt: ["label=disable"]` in a `compose.override.yaml`).

## Who starts the workers

The control plane reaches a worker by its URL and nothing else. Somebody has to start the worker,
and `glaise serve` knows three answers, chosen with `--launch` (or `GLAISE_LAUNCH`):

| Launch | Who starts the workers | Used by |
| --- | --- | --- |
| `external` (the default) | Somebody else: Docker Compose starts one container per worker, and `--worker name=url` (`GLAISE_WORKERS`) says where each one is | `compose.yaml`, `compose.gpu.yaml` |
| `demo` | The control plane itself: it starts the six simulated workers as processes of this machine, from the `glaise-mock-worker` installed beside it, each on a local port the system picks | The Linux archive (`glaise-demo`) |
| `local` | The control plane itself: it starts each real worker whose engine is installed on this machine, from that engine, each on a local port the system picks ([ADR 0063](../decisions/0063-an-engine-is-a-folder-installed-by-uv-from-the-locks-of-the-package.md)) | The Linux archive (`glaise-studio`) and the desktop application on a machine with an NVIDIA driver |

A worker the control plane started is its own to look after:

- **Restarted when it stops.** After 1 second the first time, then 2, 4, 8 and 16 seconds. A
  worker that stops six times in a row just after its start is left stopped: the interface shows
  it as unreachable, the log of the control plane says how each attempt ended, and the worker's
  own log usually says why. One that ran for a minute before stopping starts the count again. The
  rule is a pure function, `glaise_core::restart`.
- **Stopped with the control plane.** On Ctrl-C or SIGTERM each worker is asked to stop at once,
  while the server lets its requests end, then killed if it has not stopped within five seconds;
  the control plane ends when none is left. Windows has no signal that asks a process to stop:
  a worker is ended at once there. The requests get five seconds too, with or without workers
  started here: one that is still under way then (an upload whose sender went silent) is not
  waited for any longer and ends with the process, as does a copy of files under way. So a
  control plane asked to stop always ends, even when nobody is left to kill it, as one that is
  killed does: what it was writing at that moment may be left half done.
- **Stopped by closing a pipe, too.** With `--stop-when-stdin-closes`, the control plane stops
  in the same order when its standard input is closed. A program that started it and kept the
  other end of a pipe, as the desktop application does, asks for a clean stop that way on every
  system, and the pipe closes by itself if that program dies. The option is not for a terminal,
  a container or a service, whose standard input is often closed from the start.
- **Says where it listens.** With `--ready-file <path>`, the control plane writes there, once it
  listens and its workers are being started, one line of JSON:
  `{"listen":"127.0.0.1:7900","pid":4242}`. The program that started it learns from that file when
  the interface can be loaded and from where, even when it left the port to the system
  (`--listen 127.0.0.1:0`), and never mistakes another Glaise3D that listens on the same machine
  for the one it started. `listen` is the socket address that was bound, not a URL: such a program
  asks for a loopback address. The file is removed when a stop is asked for; a control plane that
  was killed leaves it behind, so each start is given a path of its own.
- **Never left behind.** A worker ends with a control plane that died without having stopped it
  (killed, crashed): on Linux the kernel kills it, on Windows the workers are in a job object
  that the system closes with the control plane. macOS has no such tie. What a real worker
  starts itself (llama.cpp's server, the rig and animation tools and what they start) ends with
  the worker, however the worker ended: the worker SDK hands each such process group to a small
  keeper process, which kills the groups still running when the worker is gone.
- **Logged.** What a worker prints goes to `logs/<worker>.log` in the data directory. A log that
  passed 8 MiB is moved to `<worker>.log.1` when the worker next starts.

### The real workers without Docker

With `--launch local`, an engine is a folder under `--engines-dir` (`GLAISE_ENGINES_DIR`,
`engines` in the data directory by default), one per worker. It is installed by
`glaise_engines`, a small Python program shipped with the code of the workers
(`workers/engines/`), which uv runs:

```sh
uv run --no-project --python 3.12 python -m glaise_engines install judge \
  --engines ~/.local/share/glaise3d/engines --workers workers --version 1.2.0
```

It installs the worker's locked Python environments, the files their authors publish (llama.cpp,
natten, flash-attn), and the parts each release publishes for the shape, rig and animation
workers (`GLAISE_ENGINE_PARTS` gives another folder or address for them, which a build of the
sources needs: it has no release). The control plane then starts every worker whose engine is
installed, with the code of the workers from `--workers-dir` (`GLAISE_WORKERS_DIR`,
`../share/glaise3d/workers` from the executable by default) and the model files under
`--models-dir` (`GLAISE_MODELS_DIR`, `models` in the data directory by default). A worker whose
engine is not installed is not started.

The control plane installs and deletes engines itself when it is asked to:
`POST /api/v1/engines/{worker}/install` and `DELETE /api/v1/engines/{worker}`. The state of each
engine (absent, installing with its step, installed, out of date, failed with the reason) and its
size are in `GET /api/v1/system` and in the `engines` event; an engine is out of date when one of
the lock files it was installed from is no longer the one of the package. The worker of an engine
starts as soon as its installation ends, and stops before its engine is deleted or installed
again. What uv prints goes to `logs/engine-<worker>.log` in the data directory. The Models window
shows the engines, and a stage without a worker offers to install its engine.

## Desktop packages

Installable packages for Linux, Windows and macOS are the long-term goal. Three shapes are
possible, and the architecture keeps all of them reachable
([ADR 0014](../decisions/0014-desktop-packaging-stays-open.md)):

| Shape | What the package contains | What it relies on |
| --- | --- | --- |
| Launcher | A small desktop application that checks the machine, starts the containers and opens the interface | Docker on the user's machine |
| Native | The control plane binary plus managed Python environments for the workers; on Linux since 1.2.0, the archive and the desktop AppImage | Working GPU drivers; much more packaging work per platform |
| Client | Only the interface and the control plane, connected to a machine that has the GPU | A reachable Glaise3D server |

What makes this possible is the split described in the [overview](overview.md): the control plane
is one static binary with no Python in it, and it reaches workers only through a network protocol.
Whether a worker runs in a container, in a local process or on another machine is a detail of how
it is launched.

The [native packages](native-packages.md) page plans the native shape for Linux first, in steps,
and lists the tracks open for Windows and macOS.
