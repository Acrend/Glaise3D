---
title: "ADR 0034: A release is a tag pushed by the owner"
description: GitHub flow on main; the owner of the repository alone pushes a version tag, and the tag publishes the images and the release.
sidebar:
  label: "0034 Release on a tag"
---

**Status:** Accepted · amended by [0047](0047-a-release-tag-has-no-v.md) · **Date:** 2026-12-06

Supersedes the release mechanism of
[ADR 0011](0011-conventional-commits-and-release-please.md). Conventional Commit titles and
squash merges, from the same record, stay.

## Context

ADR 0011 let release-please compute the next version and cut the release when a generated pull
request was merged. Before the first publication the owner of the repository asked for something
simpler to reason about: the plain GitHub flow, and a release that happens when, and only when,
they push a tag. Nobody else, person or automation, decides that a version exists.

## Decision

- **GitHub flow.** One long-lived branch, `main`, always releasable. Every change is a short
  branch from `main`, a pull request, the checks, a squash merge. No development or release
  branches.
- **A release is a tag `vX.Y.Z` on a commit of `main`**, pushed by the owner. A suffix marks a
  pre-release: `v1.0.0-rc.1`.
- **Only the owner creates, moves or deletes a `v*` tag.** The rule is a file,
  `.github/rulesets/tags.json`, imported once in the settings like the rules of `main`
  ([ADR 0033](0033-repository-rules-that-carry-to-several-repositories.md)); the repository
  administrator is its only bypass. The `Release` workflow checks it again: a tag pushed by
  anyone else, or outside `main`, fails before anything is built.
- **The tag does the rest.** The workflow builds and publishes the seven images, then creates
  the GitHub release with notes generated from the pull requests merged since the previous tag.
  The release comes last, so a published release always has its images.
- **The tag is the only place where the version is written.** `version.txt` stays at `0.0.0` in
  the sources, which is what a build from the sources reports; the build of a released image
  writes the version of its tag there. `compose.yaml` and `compose.gpu.yaml` pull `latest`
  unless `GLAISE_VERSION` names a release.
- **The owner chooses the number**, following Semantic Versioning: the titles merged since the
  last tag say whether it is a fix or a new capability.

## Consequences

- No bot opens pull requests or pushes tags, and no release token is needed.
- The next version number is no longer computed: choosing it wrongly is possible, and a tag
  that was pushed should not be moved. A wrong release is followed by a new one.
- The Compose files of an old commit no longer pin the images of their time: a reproducible
  install sets `GLAISE_VERSION`.
- The risk recorded in ADR 0011 (release-please on a SHA-256 repository) is gone.
- The tag ruleset must be imported by hand once, like the ruleset of `main`.

## Alternatives considered

- **Keep release-please.** A reviewable changelog and computed numbers, but a release is then
  cut by merging a pull request written by a bot, which is not what the owner wants to hold.
- **A version file checked against the tag.** The version would be readable in the sources, at
  the price of a pull request before every tag.
- **A release started from the Actions tab.** The workflow would create the tag: the opposite of
  the request.
