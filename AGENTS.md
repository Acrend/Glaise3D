# AGENTS.md

Instructions for AI coding agents working in this repository, and a quick orientation for humans.
This file must stay short and true: if a command or path below stops being correct, fix it in the
same pull request.

## What this repository is

Glaise3D is a local-first AI studio that turns a text prompt or an image into a textured 3D model,
then rigs and animates it, on the user's own GPU. This repository is the ground-up rewrite of a
working prototype. The prototype's code is not published here; what was learned from it is recorded
in the [origins report](docs/src/content/docs/history/origins.md).

**Current phase: released.** 1.0.0 came out on 6 December 2026 with the features of the prototype
kept for it, and later releases add to it (the
[releases page](https://github.com/Acrend/Glaise3D/releases) lists them). The
control plane and the interface exist and run without a GPU against simulated workers, from the
prompt to an animated clip. Six real workers exist. Five need an NVIDIA GPU: the image worker
(FLUX.2 klein 4B by default, also FLUX 3 Klein and Qwen-Image 2.1 Turbo), which also edits a picture
and draws a character and its pieces, the shape worker (TRELLIS.2 4B, or Pixal3D), the judge worker
(three models in llama.cpp, Qwen3.5 9B by default), which reviews pictures and 3D models, the rig
worker (SkinTokens or UniRig), which gives a 3D model a skeleton, and the animation worker
(UniMate), which makes a clip for a rig from a sentence. The model of each role is chosen per
request ([ADR
0029](docs/src/content/docs/decisions/0029-a-task-runs-with-one-of-several-models.md)). The assembly
worker has no model and runs on the CPU: it places the pieces of a character and merges them into
one model. UniMate forbids commercial use: it is downloaded only when the user agrees. One request
can chain a picture, its 3D model, its rig and its clips. The memory budget is detected from the
machine, and models are parked, unloaded, downloaded and deleted from the interface. The real
workers run in containers or, on Linux, without Docker: `glaise serve --launch local` starts them
from engines installed from the Models window, and the desktop AppImage does so when it finds an
NVIDIA driver. The interface
follows the layout of the prototype (one viewer in the centre, a tab per stage, a library of
thumbnails). Check the [roadmap](docs/src/content/docs/guide/roadmap.md) before assuming a component
exists.

## Map

| Path | Contents |
| --- | --- |
| `README.md`, `README.fr.md` | Project front page, English and French |
| `crates/glaise-protocol/` | Types of the public API and of the worker protocol: the source of every generated schema |
| `crates/glaise-core/` | The rules, with no I/O: job states, scheduling, memory planning |
| `crates/glaise-server/` | The control plane (`glaise` binary): HTTP API, SQLite store, engine loop |
| `crates/glaise-mock-worker/` | A worker that speaks the real protocol and fakes its results (demo, tests) |
| `protocol/` | OpenAPI documents **generated** from the Rust types. Never edit by hand: `task protocol:generate` |
| `ui/` | The interface: Svelte 5, SvelteKit (static), TypeScript; English and French catalogues |
| `docker/`, `compose.yaml` | The application image and the plain `docker compose up`, which pulls the released image |
| `compose.build.yaml` | Overlay on `compose.yaml` that builds the application image from the sources |
| `docker/workers/` | Images of the real model workers (GPU), built from the repository root |
| `docker/archive.Dockerfile`, `packaging/linux/` | The Linux archive (static control plane, interface, demo launcher), attached to each release |
| `desktop/`, `docker/appimage.Dockerfile` | The desktop application: a window (Electron, TypeScript) around the interface, which starts the control plane of its package; an AppImage for Linux, built around the files of the Linux archive ([ADR 0058](docs/src/content/docs/decisions/0058-the-desktop-application-is-a-window-around-the-interface.md)) |
| `compose.gpu.yaml` | Overlay on `compose.yaml` that swaps the simulated workers for the real ones (released images) |
| `compose.gpu.build.yaml` | Overlay on `compose.gpu.yaml` that builds the six worker images from the sources |
| `docs/` | Documentation site (Astro Starlight): configuration and a small link plugin |
| `docs/src/content/docs/` | The pages: plain Markdown, also readable on GitHub |
| `docs/src/content/docs/decisions/` | Architecture decision records (ADRs): one decision per file, with a status |
| `docs/src/content/docs/architecture/` | Target architecture and the plans derived from the decisions |
| `docs/src/content/docs/history/` | What the prototype did, measured and learned |
| `workers/sdk/` | The Python worker SDK (`glaise_worker`): standard library only, implements worker protocol v1 |
| `workers/image/` | The image worker (`glaise_image`): text to image with FLUX.2 klein 4B, FLUX 3 Klein or Qwen-Image 2.1 Turbo; its unit tests need no GPU |
| `workers/shape/` | The shape worker (`glaise_shape`): image to textured 3D model with TRELLIS.2 or Pixal3D; its unit tests need no GPU |
| `workers/judge/` | The judge worker (`glaise_judge`): quality review of a picture or of a 3D model by one of three vision models in llama.cpp; its unit tests need no GPU |
| `workers/rig/` | The rig worker (`glaise_rig`): skeleton and skin weights with SkinTokens or UniRig, run as a child process in its own locked environment (`tool/` for SkinTokens, `unirig-tool/` for UniRig); its unit tests need no GPU |
| `workers/animation/` | The animation worker (`glaise_animation`): a clip for a rigged model from a sentence with UniMate, run as child processes in their own locked environment (`tool/`), and the clothes of a rig, cut and simulated with Blender in that environment ([ADR 0066](docs/src/content/docs/decisions/0066-clothes-are-cut-to-the-collider-of-a-rig-and-simulated-by-blender.md)); its unit tests need no GPU |
| `workers/assembly/` | The assembly worker (`glaise_assembly`): places the pieces of a character and merges them into one GLB with one texture atlas; no model, no GPU |
| `workers/engines/` | The installer of the engines (`glaise_engines`): installs each worker's locked environments and files into a folder of the user's machine, for `glaise serve --launch local` without Docker; `docker/engine-parts.Dockerfile` builds the compiled parts each release publishes for them ([ADR 0063](docs/src/content/docs/decisions/0063-an-engine-is-a-folder-installed-by-uv-from-the-locks-of-the-package.md)); standard library only |
| `workers/examples/` | Example workers written with the SDK; the SDK tests drive the demo worker |
| `e2e/` | Playwright tests: `tests/` for the documentation site, `app/` for the application, `desktop/` for its desktop window |
| `scripts/` | Small POSIX shell helpers used by Task and CI |
| `Taskfile.yml`, `compose.dev.yaml` | Developer entry point and the tool containers behind it |
| `.github/` | Workflows, issue and pull-request templates, dependency update config |
| `data/` | Local outputs (screenshots, reports). Ignored by git, never committed |
| `graphify-out/` | Local knowledge graph of the repository, if you build one. Ignored by git |

## Commands

Everything runs in containers. The only host requirements are Docker with Compose 2.24.4 or newer
and [Task](https://taskfile.dev) (the binary is called `go-task` on some Linux distributions).

| Command | Effect |
| --- | --- |
| `task` | List every task |
| `task up` / `task down` | Build and start the application in demo mode on <http://localhost:7900>, stop it (either variant) |
| `task up:release` | Start the released images without building (`task up:release:gpu` with the real workers; `GLAISE_VERSION=1.0.0-rc.1` for a pre-release) |
| `task ci` | Run everything CI runs. **Run this before pushing.** |
| `task lint` | All linters: Markdown, workflows, shell scripts, Dockerfiles, links, Rust, interface, desktop window, generated protocol files, Python |
| `task test:rust` | Rust unit tests, and the control plane driven against simulated workers |
| `task test:windows` | The Rust checks on a Windows machine with Rust installed, outside containers, as the `windows` job of CI. Not in `task ci` |
| `task test:ui` | Unit tests of the interface |
| `task test:desktop` | Unit tests of the desktop window |
| `task up:gpu` | The same with the real workers (NVIDIA GPU, 8 GB of memory or more: `scripts/build-images.sh` sizes the build to the memory; the first jobs download about 44 GB) |
| `task test:gpu` | Smoke test through the public API of the running `task up:gpu` stack. Not in `task ci` |
| `task test:gpu:pieces` | The same for the pieces, the assembly and the memory budget. Not in `task ci` |
| `task test:gpu:tiers` | Measures what the image and shape models need under smaller VRAM budgets. Not in `task ci` |
| `task test:app` | Playwright against a demo stack of its own, built from the sources (port 7909, removed after a success), screenshots in `data/shots/app/` |
| `task package:linux` / `task test:archive` | Build the Linux archive into `data/dist/`, then try it in a bare Alpine container |
| `task package:windows` / `task test:windows:window` | On a Windows machine, outside containers: build the installer of the desktop application into `data/dist/`, then start, close and kill the packaged application, as the `installer` job of CI. Not in `task ci` |
| `task package:appimage` / `task test:appimage` | Build the desktop application around that archive as an AppImage into `data/dist/`, then drive its window and start it on clean Ubuntu, Debian and Fedora systems |
| `task fmt` | Format Rust, interface and Python sources |
| `task protocol:generate` | Regenerate `protocol/` and the TypeScript API types after changing a protocol type |
| `task cargo -- <args>` | Run cargo in the toolchain container |
| `task docs:dev` | Documentation site with hot reload |
| `task docs:build` | Build the static site |
| `task lint:python` | Ruff on the worker SDK and the workers, a check that the generated `protocol.py` is current, and that the lock files of the rig and animation tools match their manifests |
| `task test:python` | pytest on the worker SDK (Python 3.10 and the newest supported one) and on the workers |
| `task test:site` | Playwright checks of the built site, screenshots in `data/shots/site/` |
| `task security` | Secrets in the history, known vulnerabilities, bill of materials: reports in `data/security/`, never fails |
| `task lint:pr-title -- "feat(ui): add the viewer"` | Check a pull-request title |

CI calls the same tasks. If a check fails in CI, reproduce it locally with the task of the same name.

## Where things go

- A change to what the control plane and a worker (or the interface) say to each other starts in
  `crates/glaise-protocol`, then `task protocol:generate`. The generated files are committed.
- A rule (which job may start, which model must leave memory) is a pure function in
  `crates/glaise-core`, with unit tests. The server gathers facts and carries decisions out.
- If it needs a model, a GPU tensor or Blender, it lives in a worker, never in the control plane.
- Every text shown in the interface comes from `ui/src/lib/i18n/`. Write each new or changed
  message in `en.ts` and `fr.ts`; leave the other catalogues alone, they are translated in passes
  and fall back on English meanwhile ([ADR 0048](docs/src/content/docs/decisions/0048-more-interface-languages-english-and-french-kept-complete.md)).

## Rules

1. **English in the repository.** Code, comments, commit messages, documentation and issue text are
   in English. Maintainers may talk to you in French: answer in their language, commit in English.
   French content lives only in `README.fr.md` and `docs/src/content/docs/fr/`.
2. **One logical change per pull request**, titled as a [Conventional
   Commit](https://www.conventionalcommits.org/en/v1.0.0/): `feat(ui): add the viewer`. Pull
   requests are squash-merged and the title becomes a line of the release notes, so choose the type
   honestly (`!` marks a breaking change). A release is a tag that only the owner pushes: never
   create or push a tag.
3. **Decisions are written down.** A choice with lasting consequences (a dependency that shapes the
   design, a protocol, a storage format, a process) needs a record in
   `docs/src/content/docs/decisions/`. Do not work against an accepted record: propose a new one
   that supersedes it.
4. **Never commit** secrets, `.env` files, model weights, anything under `data/`, or build output.
5. **Do not weaken the pipeline to get a green check.** No skipped tests, no `continue-on-error`, no
   action referenced by a mutable tag. If a check is wrong, fix the check in its own pull request.
6. **Justify new dependencies** in the pull-request description and check their licence. Code in
   this repository is Apache-2.0; the models it drives have their own licences, which are tracked
   as data and shown to the user.
7. **Readable beats clever.** Small modules, plain names, comments that explain why. A newcomer
   should be able to follow a file top to bottom.
8. **Report honestly.** The pull-request description says what was tested, how, and what was not.
   Attach screenshots for any visible change.

## Definition of done

- `task ci` passes locally.
- Documentation is updated in the same pull request as the behaviour it describes.
- The pull-request title passes `task lint:pr-title`.
- No unrelated changes, no commented-out code, no leftover debug output.
