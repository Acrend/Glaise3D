# AGENTS.md

Instructions for AI coding agents working in this repository, and a quick orientation for humans.
This file must stay short and true: if a command or path below stops being correct, fix it in the
same pull request.

## What this repository is

Glaise3D is a local-first AI studio that turns a text prompt or an image into a textured 3D model,
then rigs and animates it, on the user's own GPU. This repository is the ground-up rewrite of a
working prototype. The prototype's code is not published here; what was learned from it is recorded
in the [origins report](docs/src/content/docs/history/origins.md).

**Current phase: foundations (v0.0.x).** There is no application code yet. The repository holds the
documentation site, the decision records, the CI/CD pipeline and the release automation. Check
the [roadmap](docs/src/content/docs/guide/roadmap.md) before assuming a component exists.

## Map

| Path | Contents |
| --- | --- |
| `README.md`, `README.fr.md` | Project front page, English and French |
| `docs/` | Documentation site (Astro Starlight): configuration and a small link plugin |
| `docs/src/content/docs/` | The pages: plain Markdown, also readable on GitHub |
| `docs/src/content/docs/decisions/` | Architecture decision records (ADRs): one decision per file, with a status |
| `docs/src/content/docs/architecture/` | Target architecture and the plans derived from the decisions |
| `docs/src/content/docs/history/` | What the prototype did, measured and learned |
| `e2e/` | Playwright tests (they exercise the documentation site until the app exists) |
| `scripts/` | Small POSIX shell helpers used by Task and CI |
| `Taskfile.yml`, `compose.dev.yaml` | Developer entry point and the tool containers behind it |
| `.github/` | Workflows, issue and pull-request templates, dependency update config |
| `data/` | Local outputs (screenshots, reports). Ignored by git, never committed |
| `graphify-out/` | Local knowledge graph of the repository, if you build one. Ignored by git |

## Commands

Everything runs in containers. The only host requirements are Docker with Compose v2 and
[Task](https://taskfile.dev) (the binary is called `go-task` on some Linux distributions).

| Command | Effect |
| --- | --- |
| `task` | List every task |
| `task ci` | Run everything CI runs. **Run this before pushing.** |
| `task lint` | All linters: Markdown, workflows, repository links |
| `task docs:dev` | Documentation site with hot reload |
| `task docs:build` | Build the static site |
| `task test:site` | Playwright checks of the built site, screenshots in `data/shots/site/` |
| `task lint:pr-title -- "feat(ui): add the viewer"` | Check a pull-request title |

CI calls the same tasks. If a check fails in CI, reproduce it locally with the task of the same name.

## Rules

1. **English in the repository.** Code, comments, commit messages, documentation and issue text are
   in English. Maintainers may talk to you in French: answer in their language, commit in English.
   French content lives only in `README.fr.md` and `docs/src/content/docs/fr/`.
2. **One logical change per pull request**, titled as a
   [Conventional Commit](https://www.conventionalcommits.org/en/v1.0.0/): `feat(ui): add the viewer`.
   Pull requests are squash-merged and the title drives the next version number, so choose the type
   honestly (`feat` and `fix` appear in release notes, `!` marks a breaking change).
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
