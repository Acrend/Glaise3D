---
title: Architecture overview
description: The prototype as built, what the rewrite keeps, what it changes, and the architecture of the rewrite.
sidebar:
  order: 1
---

> [!NOTE]
> This page describes the rewrite as it is built. Each choice is argued in a
> [decision record](../decisions/index.md).

## The prototype, as built

The prototype is a set of containers started by Docker Compose and driven through a Taskfile.

```mermaid
flowchart LR
  UI["Browser UI<br/>HTML, CSS, JS, no build step"]
  GW["Gateway (FastAPI)<br/>job queue, library, VRAM arbitration"]
  IMG["image worker<br/>Diffusers"]
  TRI["3D worker<br/>TRELLIS.2, Pixal3D"]
  JDG["judge worker<br/>llama.cpp"]
  RIG["rig worker<br/>UniRig, SkinTokens, UniMate"]
  DISK[("data/<br/>model cache, creations")]
  UI -- "REST, polling" --> GW
  GW -- "HTTP, polling" --> IMG & TRI & JDG & RIG
  GW --> DISK
  IMG & TRI & JDG & RIG --> DISK
```

Every worker is a small HTTP server exposing the same seven operations: `status`, `run`, `cancel`,
`load`, `park`, `unload`, `config`. It runs one job at a time and keeps its model loaded between
jobs. The gateway runs one GPU job at a time. Before starting a worker it makes room: the other
workers either *park* their model in system RAM, from which it returns in seconds, or unload it.

A simulation mode replaces the workers with fakes inside the gateway, which lets the whole
interface be tested by Playwright without a GPU.

## What the rewrite keeps

- **One process per model family.** Research code pins conflicting versions of PyTorch, CUDA
  extensions and Blender. Separate containers are the only arrangement that survived.
- **The worker contract** (ten operations today) and the *park in RAM* idea, which is what makes a
  32 GB card usable for models that do not fit together.
- **One GPU job at a time**, decided by the control plane, never by the workers.
- **Simulation mode**, promoted from a test trick to a first-class way of running the application.
- **The developer workflow:** Task, Docker Compose, Playwright with screenshots.
- **Files on disk for creations.** A library is a folder you can back up and browse.

## What changes, and why

| Area | Prototype | Rewrite | Reason |
| --- | --- | --- | --- |
| Control plane | One 2,365-line Python file | A Rust workspace of small crates | Readable modules, one static binary, a base for desktop packaging ([ADR 0005](../decisions/0005-rust-control-plane-python-model-plane.md)) |
| Contracts | Untyped dictionaries on both sides | Typed schema, generated clients | A change that breaks a worker or the UI fails at build time ([ADR 0006](../decisions/0006-typed-worker-protocol.md)) |
| Interface | One 2,351-line script, no build | Components in TypeScript | Testable units, typed API calls, translations ([ADR 0007](../decisions/0007-web-interface-stack.md)) |
| Simulation | Fake workers inside the gateway | A mock worker that speaks the real protocol | The tested code path is the shipped one |
| State | JSON files, queue in memory | SQLite for metadata, files for artefacts | A queue that survives a restart, a searchable library ([ADR 0008](../decisions/0008-sqlite-metadata-files-artefacts.md)) |
| Progress | Polling | Server-sent events to the browser | Less latency and load, simpler UI code |
| Images | Compiled for one GPU generation | Extensions built once for RTX 30, 40 and 50 | Other people can run it ([ADR 0010](../decisions/0010-gpu-images-built-once.md)) |
| Language | French | English, bilingual interface | Open to contributors ([ADR 0003](../decisions/0003-english-repository-bilingual-interface.md)) |

## The architecture of the rewrite

```mermaid
flowchart LR
  UI["Web interface<br/>Svelte, TypeScript"]
  subgraph control["Control plane · Rust"]
    API["HTTP API<br/>and event stream"]
    Q["Job queue<br/>and scheduler"]
    RM["Memory planner<br/>VRAM and RAM budget"]
    LIB["Library"]
  end
  subgraph models["Model plane · Python"]
    W1["image worker"]
    W2["shape worker"]
    W3["judge worker"]
    W4["rig worker"]
    W5["animation worker"]
    W6["assembly worker<br/>CPU, no model"]
  end
  MOCK["mock worker · Rust<br/>no GPU"]
  DB[("SQLite")]
  FS[("Files<br/>library, model cache")]
  UI --> API
  API --> Q
  Q --> RM
  Q -- "worker protocol" --> W1 & W2 & W3 & W4 & W5 & W6 & MOCK
  API --> LIB
  LIB --> DB & FS
  W1 & W2 & W3 & W4 & W5 & W6 --> FS
```

### Control plane (Rust)

One binary, `glaise`, with no model code in it.

- **API.** REST and JSON for commands, one server-sent event stream for job progress and machine
  status. The OpenAPI document is generated from the Rust types and committed, so the interface
  client and the documentation cannot drift from the code.
- **Job queue and scheduler.** Jobs are rows in SQLite: they survive a restart, and an interrupted
  job is reported as such instead of vanishing. One GPU lane; work on the CPU, such as the
  assembly of a character, does not wait behind it.
- **Memory planner.** The rule that decides who holds VRAM and RAM is a pure function in
  `glaise-core`, unit-tested without a worker. The server reads the machine (the card, its VRAM,
  the RAM), detects a [budget](../guide/hardware.md) that the user can replace, and uses the
  needs each model declares to decide between parking and unloading
  ([ADR 0024](../decisions/0024-the-memory-budget-is-detected-and-models-are-managed-from-the-interface.md)).
- **Library.** Creations, their versions and their files. Models and their licences are not a
  file of the control plane: each worker declares them in its manifest, and the control plane
  relays them to the interface.
- **Command line.** `glaise serve` and `glaise openapi`. Models are managed and a library of the
  prototype is imported through the public API, from the interface.

### Model plane (Python)

Workers stay in Python because the models are Python: PyTorch, Diffusers, research repositories,
Blender as a module. Each worker has its own pinned environment: in a container, or, without
Docker, in an engine folder installed by uv
([ADR 0063](../decisions/0063-an-engine-is-a-folder-installed-by-uv-from-the-locks-of-the-package.md)).

A small shared package, the **worker SDK**, implements the protocol once: HTTP server, job life
cycle, progress and cancellation, memory measurement, error mapping. A worker only writes its task
handlers ([writing a worker](../contributing/writing-a-worker.md)).

The **mock worker** implements the same protocol with canned stages and synthetic outputs. Tests
and the no-GPU demo use it; the control plane cannot tell the difference.

### Interface

A single-page application in Svelte 5 and TypeScript, built by SvelteKit as static files and
served by the control plane. The viewer is built on three.js. Text goes through typed message
catalogues: English and French are kept complete, seven more languages are translated in passes and
fall back on English ([ADR 0048](../decisions/0048-more-interface-languages-english-and-french-kept-complete.md)).

### The rule for what goes where

> If it needs a model, a GPU tensor or Blender, it lives in a Python worker. Everything else lives
> in the Rust control plane.

Image and mesh post-processing stays with the worker that owns the data. Moving a hot spot to Rust
is an optimisation that must be justified by a [measurement](performance.md), not a goal.

## Repository layout

```text
crates/
  glaise-core/         the rules, with no I/O: job states, scheduling, memory planning
  glaise-protocol/     types shared by the API and the worker protocol; source of the schemas
  glaise-server/       HTTP API, events, SQLite store, engine loop; builds the `glaise` binary
  glaise-mock-worker/  a worker that speaks the real protocol and fakes its results
workers/
  sdk/                 Python package implementing the worker protocol
  image/ shape/ judge/ rig/ animation/ assembly/     one directory per worker: code, lock, tests
  engines/             installer of the worker engines, for running without Docker
  examples/            example workers written with the SDK
docker/                the application image, the packages and, under workers/, one Dockerfile per worker
ui/                    web interface
desktop/               the desktop window around the interface (Electron)
packaging/linux/       launchers and README of the Linux archive
protocol/              generated OpenAPI documents, committed
e2e/                   Playwright tests: tests/ for this site, app/ for the application, desktop/ for the window
scripts/               small POSIX shell helpers used by Task and CI
docs/                  this site
compose.yaml           run mode for users: pulls the released images
compose.build.yaml     overlay: builds the application image from the sources
compose.gpu.yaml       overlay: the real workers, from released images
compose.gpu.build.yaml overlay: builds the worker images from the sources
compose.dev.yaml       the tool containers behind the Taskfile
Taskfile.yml           developer entry point
```

## Testing strategy

| Level | What it proves | Runs |
| --- | --- | --- |
| Unit | Scheduling and memory rules; worker task helpers; interface logic | Every pull request |
| Contract | Control plane, SDK and mock worker agree with the committed protocol documents | Every pull request |
| End to end | The interface works against the control plane and mock workers; screenshots are kept | Every pull request |
| GPU smoke | The real workers complete a small chain through the public API | By hand, on a machine with a GPU (`task test:gpu`, `task test:gpu:pieces`, `task test:gpu:tiers`) |

There is no benchmark harness in the repository: the measurements of the
[hardware](../guide/hardware.md) and [performance](performance.md) pages were taken by hand, on
the dates they give.
