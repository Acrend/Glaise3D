---
title: "ADR 0033: Repository rules that carry over to several repositories"
description: The rules of the main branch, the checks and the security reports are files, so a second repository can adopt them.
sidebar:
  label: "0033 Rules for several repositories"
---

**Status:** Accepted · **Date:** 2026-12-06

## Context

Glaise3D lives in one repository: control plane, interface, worker SDK, six workers,
documentation. Before the first publication its rules existed only as habits and as text in
`CONTRIBUTING.md`. Two things are expected after 1.0: contributors other than the maintainer,
and code that leaves this repository (a worker written by someone else, the SDK published on
its own, the documentation site). Rules set by hand in the settings of one repository do not
follow the code when it moves.

## Decision

- **One repository until a part has its own release rhythm.** The worker protocol is the
  contract: a worker that only needs the published SDK and the protocol document can live
  elsewhere. Nothing is split for 1.0.
- **The rules of `main` are a file**: `.github/rulesets/main.json`, imported in
  Settings → Rules → Rulesets. No direct push, no force push, linear history, squash merge
  only, the checks `ok` (CI) and `conventional` (pull-request title) required, review threads
  resolved. Zero required approvals while there is one maintainer; the number rises with the
  second one, and code-owner review with it.
- **Every check is a task.** Workflows only call `task <name>`, so a second repository copies
  `Taskfile.yml` targets or calls the workflow: `security.yml` accepts `workflow_call`.
- **Security checks report before they block.** gitleaks over the whole history, trivy for
  known vulnerabilities, container settings and the bill of materials (CycloneDX). They run
  on pull requests, on `main` and weekly, keep their reports as an artefact and never fail.
  A later record decides which findings block.
- **Actions are pinned by commit, tools by version**, and Dependabot updates both.
- **A repository that joins the project** takes: the ruleset, `CODEOWNERS`, the
  pull-request title check, the security workflow, the licence and `SECURITY.md`. It declares
  the version of the worker protocol it speaks, and its CI runs the SDK tests of that version.

## Alternatives considered

- **Organisation-wide rulesets and a `.github` repository.** The right home once there is an
  organisation; the repository belongs to a personal account today. The files move there
  unchanged.
- **Blocking security checks from the first day.** The first run lists about a hundred known
  vulnerabilities in libraries pinned by the models: every pull request would be red for
  reasons it did not introduce.
- **Splitting now** (SDK, workers, interface). It would multiply releases and cross-repository
  pull requests while one person maintains everything.

## Consequences

- The ruleset must be imported by hand once; the file and the setting can drift, and the
  file is the reference.
- Required checks are named in the ruleset: renaming the job `ok` or `conventional` means
  editing it.
- Security findings are visible to anyone who opens the artefact of a public run.
