---
title: CI/CD
description: How the pipeline is organised, which checks are required, how to add a job, and where AI-driven steps can be attached safely.
sidebar:
  label: CI/CD
  order: 2
---

The design is recorded in [ADR 0012](../decisions/0012-ci-runs-the-taskfile.md). In short: CI runs
the Taskfile, two statuses are required, every action is pinned, and evidence is uploaded.

## The pipeline today

```mermaid
flowchart TB
  subgraph pr["On every pull request"]
    T["PR title / conventional"]
    L["CI / lint<br/>Markdown, workflows, shell scripts,<br/>Dockerfiles, links"]
    RS["CI / rust<br/>clippy, tests, generated protocol files"]
    U["CI / ui<br/>types, formatting, unit tests"]
    PY["CI / python<br/>ruff, generated types, lock files of the tools, tests on two Pythons"]
    A["CI / app<br/>image build, browser tests of the demo"]
    D["CI / docs<br/>build, browser checks, screenshots"]
    AR["CI / archive<br/>Linux archive on x86_64 and aarch64, demo run from it"]
    DK["CI / desktop<br/>AppImage of the desktop window, driven and started on clean systems"]
    WIN["CI / windows<br/>clippy and tests of the Rust workspace on Windows"]
    INS["CI / installer<br/>installer of the desktop window for Windows, application started once"]
    OK["CI / ok"]
    L --> OK
    RS --> OK
    U --> OK
    PY --> OK
    A --> OK
    D --> OK
    AR --> OK
    DK --> OK
    WIN --> OK
    INS --> OK
  end
  subgraph main["On every push to main"]
    P["Pages<br/>build and deploy the site"]
  end
  subgraph tag["When the owner pushes a tag X.Y.Z"]
    R["Release<br/>check the tag, publish the images,<br/>build the Linux archives and the AppImage,<br/>create the release"]
  end
  pr -- "squash-merge" --> main
  main -- "tag" --> tag
  W["Links<br/>weekly external link check"]
  S["Security<br/>reports, never required"]
```

| Workflow | Trigger | What it does | Local equivalent |
| --- | --- | --- | --- |
| `ci.yml` | Pull requests, pushes to `main` | Lints, tests the Rust workspace, the interface, the Python worker SDK and the workers, builds the application image and the site, runs the browser tests of both, builds the Linux archive on two architectures and runs the demo from it, builds the AppImage of the desktop window and tries it, checks and tests the Rust workspace on Windows, builds the installer of the desktop window there and starts the packaged application once | `task ci`; for the `windows` job, `task test:windows` on a Windows machine; for the `installer` job, `task package:windows test:windows:window` there |
| `pr-title.yml` | Pull request opened or edited | Checks the title convention | `task lint:pr-title -- "<title>"` |
| `pages.yml` | Pushes to `main` that touch the site | Publishes the documentation | `task docs:build` |
| `release.yml` | A tag `X.Y.Z` pushed by the owner, or run by hand with the name of a tag | Checks the tag, publishes the images, builds and tries the Linux archives and the AppImage of the desktop application, builds the parts of the shape, rig and animation engines from the images, creates the release with them | `scripts/check-release-tag.sh` for the check, `task package:linux test:archive` for an archive, `task package:appimage test:appimage` for the AppImage, `task package:engine-parts` for the engine parts |
| `images.yml` | Called by `release.yml`, or started by hand with a tag | Builds the seven images and publishes them to the GitHub Container Registry | none |
| `security.yml` | Pull requests, pushes to `main`, weekly | Reports secrets in the history, known vulnerabilities and the bill of materials. Never fails, not a required status | `task security` |
| `links.yml` | Weekly | Checks external links | `task lint:links:external` |

## Rules

1. **A job is a task.** If a check is worth running in CI it is worth running locally: add it to
   `Taskfile.yml` first, then call it from a workflow. Three steps call a script of `scripts/`
   directly instead: the title check, the tag check and the summary of the security report. The
   task of the `windows` job, `task test:windows`, is the one task that runs outside a
   container (a Windows machine cannot be had in one) and the one `task ci` leaves out: it runs
   cargo on the runner itself, with the Rust version of `docker/dev/rust.Dockerfile`.
2. **Two required statuses: `CI / ok`**, which lists every CI job in `needs`, **and
   `PR title / conventional`**. A new job is added to `needs` and nowhere else; repository
   settings do not change.
3. **No permissions by default.** Workflows declare `permissions: {}` and each job asks for what
   it needs, with a comment for anything beyond `contents: read`.
4. **Pull-request jobs get no secrets** and use the `pull_request` trigger, never
   `pull_request_target`.
5. **Actions are pinned to a commit hash**, with the version in a comment. Dependabot proposes
   updates after a seven-day cooldown.
6. **Workflows are checked** by `actionlint` and `zizmor` (`task lint:workflows`), **shell
   scripts** by `shellcheck` (`task lint:shell`) **and Dockerfiles** by `hadolint`
   (`task lint:docker`).
7. **Evidence is uploaded:** screenshots and the browser report of every run, kept 14 days.

## Adding a job

1. Add a task and make it pass locally.
2. Add a job to `ci.yml` that sets up Task and runs it. Copy an existing job.
3. Add the job's name to `needs` of the `ok` job.
4. Run `task lint:workflows`.

## Attaching AI-driven steps

The pipeline is meant to receive AI steps later: a reviewer that comments on pull requests, a
triager that labels issues, an agent that proposes a fix when a check fails. The layout already
leaves room for them:

| Extension point | What an AI step receives | Typical use |
| --- | --- | --- |
| Artefacts of `CI / docs` | Screenshots, the browser report | Visual review of a change |
| The pull request itself | Diff, description, title | Code review as comments |
| Issue forms | Structured context, outcome, acceptance criteria | Triage, or picking up a task |
| `AGENTS.md` and the decision records | The project's rules, in one place | Instructions for any agent |

The rules for such a step:

- **A new workflow, not a change to an existing one.** It must be possible to disable it without
  touching CI.
- **Never a required status.** A model's opinion informs the review; it does not gate the merge.
- **Secrets stay away from untrusted code.** A step that holds an API key must not check out and
  execute code from a fork. Run it on trusted events (a maintainer's comment or label), or have it
  read artefacts produced by the unprivileged CI run.
- **Comment, do not push,** unless a maintainer asked for a change. An agent that writes opens its
  own pull request under a dedicated identity, so its work is reviewed like anyone's.
- **Bound the cost:** a timeout, a concurrency group, and a trigger a human controls.

## Repository settings

These are set once by the repository owner. They cannot be expressed in files.

| Setting | Where | Value |
| --- | --- | --- |
| Pages source | Settings → Pages → Build and deployment | GitHub Actions |
| Default branch protection | Settings → Rules → Rulesets → import `.github/rulesets/main.json` | Require a pull request; require status checks `CI / ok` and `PR title / conventional`; block force pushes and deletion; require linear history; squash only |
| Merge method | Settings → General → Pull Requests | Allow squash merging only; default commit message: pull request title and description; automatically delete head branches |
| Actions permissions | Settings → Actions → General → Workflow permissions | Read repository contents; GitHub Actions may not create or approve pull requests |
| Secret scanning | Settings → Advanced Security | Secret scanning and push protection enabled; Dependabot alerts enabled, its security updates off (the locks of the model workers cannot be resolved by it) |
| Private vulnerability reporting | Settings → Advanced Security | Enabled |
| Release tags | Settings → Rules → Rulesets → import `.github/rulesets/tags.json` | Only the repository administrator creates, moves or deletes a tag, see [releases](releases.md) |
| Package visibility | Profile → Packages → each `glaise3d*` package → Package settings → Change visibility, after the first release | Public, for the seven images; see [releases](releases.md#once-after-the-first-release-make-the-images-public) |
