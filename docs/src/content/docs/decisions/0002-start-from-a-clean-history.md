---
title: "ADR 0002: Start from a clean history"
description: The prototype's git history is not imported; what it taught is preserved as a report.
sidebar:
  label: "0002 Clean history"
---

**Status:** Accepted · **Date:** 2026-12-04

## Context

The prototype's history is one week of exploration: 54 commits by one author between 28 November
and 4 December 2026, messages in French, a README that doubles as a 1,800-line lab journal, and
135 files of one-off benchmark code. The application already ran end to end at the first commit.
That history tells the story of an exploration. It is not a base other people can build on, and
none of its commits follow the convention that release automation reads.

## Decision

This repository starts with an empty history.

- The prototype's repository stays private, as an archive.
- What it taught is preserved in the [origins report](../history/origins.md): what was built,
  measured, kept and rejected.
- Code is ported piece by piece, in reviewed pull requests, not copied wholesale. A pull request
  that ports prototype code says so in its description.

## Consequences

- From the first commit, the history follows Conventional Commits, so versions and release notes
  can be computed automatically ([ADR 0011](0011-conventional-commits-and-release-please.md)).
- `git blame` stops at the port. The origins report must be good enough to make up for it.
- Nothing private from the exploration phase (local paths, experiments on third-party material)
  can leak through old commits.

## Alternatives considered

- **Import the history**, possibly rewritten. Rejected: French, non-conventional messages would
  confuse the release tooling, and every old commit would need a privacy review.
- **Squash the prototype into one commit.** Rejected: it would make the prototype's structure the
  starting point of the rewrite, which is what the rewrite is meant to change.
