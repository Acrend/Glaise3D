---
title: "ADR 0011: Conventional Commits and release-please"
description: Versions and release notes are computed from pull-request titles; a release is cut by merging a generated release pull request.
sidebar:
  label: "0011 Releases"
---

**Status:** Titles and squash merges accepted · release-please superseded by
[ADR 0034](0034-a-release-is-a-tag-pushed-by-the-owner.md) · **Date:** 2026-12-04

## Context

The maintainers want semantic versioning with automated releases. The repository will hold several
languages and, later, heavy release artefacts: container images and installers. `main` is
protected, and work arrives as pull requests from two people and their agents.

## Decision

- **Pull-request titles follow Conventional Commits** and pull requests are squash-merged, so each
  commit on `main` states its type. A check enforces the format.
- **[release-please](https://github.com/googleapis/release-please)** reads those commits and keeps
  a *release pull request* up to date with the next version number and the changelog. Merging
  that pull request creates the tag and the GitHub release.
- **One version for the whole product.** Components do not version separately.
- **Before 1.0.0:** `feat` raises the minor number, `fix` and `perf` the patch number, and a
  breaking change the minor number. Version 1.0.0 is cut on purpose, not by accident.
- The first release is forced to `0.0.1`.

## Consequences

- The pending release is visible and reviewable, by a human or an agent, before it ships.
- Version numbers in files are updated inside the release pull request, so no bot pushes to
  `main`.
- A pull request opened with the workflow's default token does not trigger CI. The release
  workflow therefore uses a dedicated token when one is configured (historical: release-please
  is gone, see [ADR 0034](0034-a-release-is-a-tag-pushed-by-the-owner.md)).
- **Risk:** this repository uses Git's SHA-256 object format, and release-please's support for it
  has not been verified. The first release is the test. The fallback is the `semantic-release`
  tool or a tag created by hand.

## Alternatives considered

- **The `semantic-release` tool.** It publishes on every qualifying merge unless restricted,
  starts at 1.0.0 and treats a breaking change in 0.x as 1.0.0 unless configured otherwise, and
  it needs a bot that can push to the protected branch to update version numbers.
- **Changesets.** Asks each pull request to add a file describing its change: more control, more
  friction, and nothing is derived from the title that is already required.
- **Manual tags.** No tooling, and no guarantee that notes and numbers match what was merged.
