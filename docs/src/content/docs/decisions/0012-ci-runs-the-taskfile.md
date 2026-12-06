---
title: "ADR 0012: CI runs the Taskfile, behind one required check"
description: CI calls the same tasks as developers, exposes a single required status, pins every action and is laid out so that new jobs, including AI-driven ones, can be added without touching the rest.
sidebar:
  label: "0012 CI design"
---

**Status:** Accepted · amended on 2026-12-06 (note below) · **Date:** 2026-12-04

## Context

Contributors are humans and agents. Both need to know, before pushing, whether CI will pass, and
to reproduce a failure locally. The maintainers also want to add AI-driven steps later (review,
triage, fixes) without redesigning the pipeline.

## Decision

- **CI calls the Taskfile.** A job is `task <name>`; no check exists only in workflow YAML.
  `task ci` runs the whole pipeline locally.
- **One required status, `CI / ok`.** It depends on every other job and fails if any of them
  failed. Branch protection names only that status, so jobs can be added, renamed or skipped by
  path without editing repository settings.
- **Least privilege.** Workflows start with no permissions and grant them per job. Jobs triggered
  by pull requests get no secrets. Third-party actions are pinned to a full commit hash and
  updated by Dependabot. Workflows are linted (`actionlint`) and audited (`zizmor`) in CI.
- **Evidence is uploaded.** Screenshots, test reports and the built site are artefacts of every
  run, readable by people and by agents.
- **Extension points are explicit.** New concerns are new jobs or new workflows that consume
  artefacts; they do not modify existing jobs. The [CI/CD guide](../contributing/ci-cd.md)
  documents how to add one, with the rules for jobs that run a model on a pull request.

## Consequences

- A red check is reproduced with the task of the same name.
- Tool versions live in one place, `compose.dev.yaml`, for laptops and CI alike.
- CI pulls tool images on every run. That costs seconds today and is revisited if it grows.

## Alternatives considered

- **Marketplace actions for each tool.** Faster to write, but local and CI behaviour diverge and
  each action is one more supply-chain dependency.
- **Each job as a required status.** Any rename breaks branch protection, and path-filtered jobs
  leave pull requests waiting for statuses that never report.

## Amendment (2026-12-06)

- **Two statuses are required, not one:** `CI / ok` and `PR title / conventional`, the check of the
  pull-request title, which lives in its own workflow. Adding a job to CI still changes `needs` of
  the `ok` job and nothing in the repository settings.

- **The built site is not uploaded as an artefact.** A run uploads the screenshots and the browser
  report of the application and of the site.

- **Three steps call a script of `scripts/` directly** instead of a task: the title check, the
  release-tag check and the summary of the security report.
