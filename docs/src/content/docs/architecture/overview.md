---
title: Architecture overview
description: The prototype as built, what the rewrite keeps, what it changes, and the proposed target architecture.
sidebar:
  order: 1
---

> [!NOTE]
> This page describes a **proposed** target. Each choice is argued in a
> [decision record](../decisions/index.md); nothing here is final until the matching record is
> accepted.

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
- **The seven-operation worker contract** and the *park in RAM* idea, which is what makes a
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

## Target architecture

```mermaid
flowchart LR
  subgraph clients["Clients"]
    UI["Web UI<br/>TypeScript"]
    DESK["Desktop shell<br/>after 1.0"]
  end
  subgraph control["Control plane · Rust"]
    API["HTTP API<br/>and event stream"]
    Q["Job queue<br/>and scheduler"]
    RM["Resource manager<br/>VRAM, RAM, profiles"]
    LIB["Library and<br/>model registry"]
  end
  subgraph models["Model plane · Python"]
    W1["image worker"]
    W2["3D worker"]
    W3["judge worker"]
    W4["rig worker"]
    MOCK["mock worker<br/>no GPU"]
  end
  DB[("SQLite")]
  FS[("Files<br/>library, model cache")]
  UI & DESK --> API
  API --> Q
  Q --> RM
  Q -- "worker protocol" --> W1 & W2 & W3 & W4 & MOCK
  API --> LIB
  LIB --> DB & FS
  W1 & W2 & W3 & W4 --> FS
```

### Control plane (Rust)

One binary, `glaise`, with no model code in it.

- **API.** REST and JSON for commands, one server-sent event stream for job progress and machine
  status. The OpenAPI document is generated from the Rust types and committed, so the interface
  client and the documentation cannot drift from the code.
- **Job queue and scheduler.** Jobs are rows in SQLite: they survive a restart, and an interrupted
  job is reported as such instead of vanishing. One GPU lane; CPU-only work such as downloads and
  thumbnails does not wait behind it.
- **Resource manager.** The logic that decides who holds VRAM and RAM, written as a state machine
  that can be unit-tested against simulated workers. It reads the machine (GPU model, VRAM, RAM),
  picks a [hardware profile](../guide/hardware.md) and uses the memory peaks recorded for each
  task to decide between parking and unloading.
- **Library and model registry.** Creations, their versions and their files. Models, licences and
  presets are data files validated against a schema, editable without touching code.
- **Command line.** `glaise serve`, `glaise doctor` (GPU, driver and container checks),
  `glaise models pull`, `glaise import` for a prototype library.

### Model plane (Python)

Workers stay in Python because the models are Python: PyTorch, Diffusers, research repositories,
Blender as a module. Each worker is a container with its own pinned environment.

A small shared package, the **worker SDK**, implements the protocol once: HTTP server, job life
cycle, progress and cancellation, memory measurement, error mapping. A worker only writes its task
handlers, with typed parameters generated from the protocol schema.

The **mock worker** implements the same protocol with canned stages and synthetic outputs. Tests
and the no-GPU demo use it; the gateway cannot tell the difference.

### Interface

A single-page application in TypeScript, built with Vite and served as static files by the
gateway. The three.js viewer and assembly editor of the prototype are kept as plain modules behind
components. Text goes through typed message catalogues, English and French.

### The rule for what goes where

> If it needs a model, a GPU tensor or Blender, it lives in a Python worker. Everything else lives
> in the Rust control plane.

Image and mesh post-processing stays with the worker that owns the data. Moving a hot spot to Rust
is an optimisation that must be justified by a [measurement](performance.md), not a goal.

## Planned repository layout

```text
crates/
  glaise-core/         domain logic: jobs, scheduler, resource manager, library (no I/O framework)
  glaise-protocol/     types shared by the API and the worker protocol; source of the schemas
  glaise-server/       HTTP API, events, static assets; builds the `glaise` binary
  glaise-mock-worker/  protocol-conformant fake workers
workers/
  sdk/                 Python package implementing the worker protocol
  image/ shape/ judge/ rig/     one directory per worker: code, environment, Dockerfile, tests
ui/                    web interface
protocol/              generated OpenAPI and JSON Schema documents, committed
registry/              models, licences and presets as data
e2e/                   Playwright tests
bench/                 reproducible benchmark harness and its fixed subject set
docs/                  this site
compose.yaml           run mode for users: pulls the released images
compose.build.yaml     overlay: builds the application image from the sources
compose.gpu.yaml       overlay: the real workers, from released images
compose.gpu.build.yaml overlay: builds the worker images from the sources
compose.dev.yaml       tool containers and development overrides
Taskfile.yml           developer entry point
```

Today `crates/`, `ui/`, `protocol/`, `e2e/`, `docs/`, the compose files and `Taskfile.yml` exist.
`workers/`, `registry/` and `bench/` arrive with the first real worker.

## Testing strategy

| Level | What it proves | Runs |
| --- | --- | --- |
| Unit | Scheduler, resource manager and library logic; worker task helpers; UI components | Every pull request |
| Contract | Gateway, SDK and mock worker agree with the committed protocol schema | Every pull request |
| End to end | The interface works against the gateway and mock workers; screenshots are kept | Every pull request |
| GPU smoke | Each real worker completes one small task | Nightly, on a machine with a GPU |
| Benchmark | Quality and speed on the fixed subject set do not regress | Before a release |

## Open questions

- How much of a prototype library `glaise import` must understand.
- Whether workers stream progress to the gateway or keep being polled. Polling survives a gateway
  restart during a long job; streaming is lighter.
