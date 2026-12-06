---
title: Releases
description: How a release is cut by a tag, who may push it, how its number is chosen and what it contains.
sidebar:
  order: 3
---

Releases follow [Semantic Versioning](https://semver.org/). A release is a tag, and only the owner
of the repository pushes it. The decision is recorded in
[ADR 0034](../decisions/0034-a-release-is-a-tag-pushed-by-the-owner.md).

## How a release happens

1. Pull requests are squash-merged into `main` with [Conventional Commit titles](workflow.md).
   `main` is always releasable.
2. When the owner wants to ship, they tag a commit of `main` and push the tag:

   ```sh
   git switch main && git pull
   git tag v0.3.0
   git push origin v0.3.0
   ```

3. The `Release` workflow checks the tag (its name, who pushed it, that it is on `main`), builds
   and publishes the seven images, builds the two Linux archives, then creates the GitHub release
   with the archives attached. Its notes are generated from
   the pull requests merged since the previous tag.

Nothing else creates a version: no bot, no release pull request, no button.

## Who may tag

Only the owner. The ruleset in `.github/rulesets/tags.json` forbids creating, moving and deleting
a `v*` tag to everyone but the repository administrator; it is imported once in
Settings → Rules → Rulesets. The workflow also refuses a tag pushed by anyone else.

A tag that was pushed is not moved. A release that went wrong is followed by a new one.

## Version numbers

There is one version for the whole product, chosen by the owner from what was merged since the
last tag.

| Change merged since the last release | Before 1.0.0 | From 1.0.0 |
| --- | --- | --- |
| At least one `feat` | minor: `0.2.1` → `0.3.0` | minor |
| Only `fix`, `perf` or `revert` | patch: `0.2.1` → `0.2.2` | patch |
| A breaking change (`!`) | minor: `0.2.1` → `0.3.0` | major |
| Only `docs`, `refactor`, `test`, `build`, `ci`, `chore` | usually no release | usually no release |

- A suffix marks a pre-release: `v1.0.0-rc.1`. Its images are tagged `1.0.0-rc.1` only, with no
  `1.0` and no `latest`, so a plain `docker compose up` does not pull it: it is started with
  `GLAISE_VERSION=1.0.0-rc.1 docker compose up`. Until a first plain release exists, `latest`
  does not exist either.
- Minor versions follow the [roadmap](../guide/roadmap.md) milestones.
- **1.0.0 is cut on purpose**, when the parity checklist is met.
- The sources always say `0.0.0` (`version.txt`): that is what a build from the sources reports.
  A released image reports the version of its tag.

## What a release contains

- The tag and the GitHub release with its notes.
- Seven container images on `ghcr.io/acrend`, tagged `X.Y.Z`, `X.Y` and `latest` (the version
  alone for a pre-release).
- Two Linux archives attached to the release, `glaise3d-X.Y.Z-linux-x86_64.tar.gz` and
  `glaise3d-X.Y.Z-linux-aarch64.tar.gz`, each with its `.sha256`: the control plane, the interface
  and the demo, as static binaries ([ADR 0037](../decisions/0037-linux-packages-come-first-and-stay-small.md)).
  Each is built on a runner of its architecture and tried in a bare Alpine container before the
  release is created.

The images are built by the reusable `Images` workflow (`.github/workflows/images.yml`) from the
tagged commit, before the release is created: a published release always has its images. The
workflow can also be started by hand from the Actions tab, with a tag, to publish the images of an
existing release again. Done on an older plain release, that moves `X.Y` and `latest` back to it:
run it again on the newest release afterwards. `compose.yaml` and `compose.gpu.yaml` pull `latest`
unless `GLAISE_VERSION` names a release.

If one image fails to build, no release is created: run the failed jobs again from the Actions
tab, the tag does not need to be pushed again.
