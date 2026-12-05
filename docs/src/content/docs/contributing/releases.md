---
title: Releases
description: How version numbers are computed, how a release is cut, and what the path from 0.0.1 to 1.0.0 looks like.
sidebar:
  order: 3
---

Releases follow [Semantic Versioning](https://semver.org/) and are computed, not typed. The
decision is recorded in [ADR 0011](../decisions/0011-conventional-commits-and-release-please.md).

## How a release happens

1. Pull requests are squash-merged into `main` with [Conventional Commit titles](workflow.md).
2. After each merge, the `Release` workflow updates a **release pull request**. It contains the
   next version number, the new section of `CHANGELOG.md` and the updated `version.txt`.
3. When the maintainers want to ship, they review and merge that pull request.
4. The workflow then creates the tag (`v0.3.0`) and the GitHub release with its notes.

Nothing else is needed: no local command, no manual tag.

## Version numbers

There is one version for the whole product.

| Change merged since the last release | Before 1.0.0 | From 1.0.0 |
| --- | --- | --- |
| At least one `feat` | minor: `0.2.1` → `0.3.0` | minor |
| Only `fix`, `perf` or `revert` | patch: `0.2.1` → `0.2.2` | patch |
| A breaking change (`!`) | minor: `0.2.1` → `0.3.0` | major |
| Only `docs`, `refactor`, `test`, `build`, `ci`, `chore` | no release | no release |

- The first release is **0.0.1**: the foundations, without an application.
- Minor versions follow the [roadmap](../guide/roadmap.md) milestones.
- **1.0.0 is cut on purpose**, when the parity checklist is met, by merging a commit whose body
  contains the line `Release-As: 1.0.0`.

## What a release contains

| Version | Artefacts |
| --- | --- |
| 0.0.x | The tag, the release notes and the documentation site |
| From 0.9.0 | Seven container images on `ghcr.io/acrend`, tagged `X.Y.Z`, `X.Y` and `latest` |
| Later | Prebuilt extension wheels, then installers |

The images are built by the reusable `Images` workflow (`.github/workflows/images.yml`), which the
`Release` workflow calls only when Release Please has just created a release, from the tagged
commit. It can also be started by hand from the Actions tab, with a tag, to publish the images of
an existing release again. Release Please keeps the default of `GLAISE_VERSION` in `compose.yaml`
and `compose.gpu.yaml` in step with each release (the `x-release-please-version` markers).

## The release token

GitHub does not start workflows for pull requests opened with a workflow's default token. Without
further setup, the release pull request therefore shows no CI status. Two ways to handle it:

- **Simple:** close and reopen the release pull request. The checks start, because the event now
  comes from a person.
- **Automatic:** create a fine-grained personal access token, or a GitHub App, limited to this
  repository with read and write access to *Contents* and *Pull requests*, and store it as the
  Actions secret `RELEASE_TOKEN`. The workflow uses it when it exists.

## Known risk

This repository uses Git's SHA-256 object format. The support of release-please for it has not
been verified. If the first release fails for that reason, the fallback is to tag by hand and
revisit the tool in a new decision record.
