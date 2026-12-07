---
title: "ADR 0047: A release tag has no v"
description: A release is the tag X.Y.Z, without a leading v; a release whose tag predates the workflow can be published again from the Actions tab.
sidebar:
  label: "0047 Release tag without v"
---

**Status:** Accepted · **Date:** 2026-12-07

Amends [ADR 0034](0034-a-release-is-a-tag-pushed-by-the-owner.md): the tag loses its `v`.
Everything else in that record stays.

## Context

ADR 0034 named a release `vX.Y.Z`. The owner tagged `1.0.0` and `1.0.1` without the `v`, as they
prefer: the `Release` workflow only listened to `v*` tags, so neither tag published images or
archives, and the tag rules of `.github/rulesets/tags.json` did not protect them either. The `v`
carries no information: the version is the same with or without it.

## Decision

- **A release is a tag `X.Y.Z` on a commit of `main`**, pushed by the owner, for example `1.0.1`.
  A suffix marks a pre-release: `1.1.0-rc.1`. A tag with a `v` is no longer a release tag.
- **The tag rules cover every tag** (`~ALL`), not only `v*`: only the owner creates, moves or
  deletes a tag.
- **A release can be published again from the Actions tab.** The `Release` workflow also runs by
  hand with the name of an existing tag. It builds the code of that tag with the workflow of
  `main`, so a tag pushed before a fix of the workflow still gets its images and its archives.
  The same checks apply: the person who runs it must be the owner, and the tag must be on `main`.

## Consequences

- `1.0.1` is published by running the workflow by hand once. `1.0.0` predates the Linux
  archives ([#31](https://github.com/Acrend/Glaise3D/pull/31)), so its code cannot build them:
  that release stays without files.
- Images keep their tags `X.Y.Z`, `X.Y` and `latest`, as before: they never had a `v`.
