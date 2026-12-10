---
title: Releases
description: How a release is cut by a tag, who may push it, how its number is chosen and what it contains.
sidebar:
  order: 3
---

Releases follow [Semantic Versioning](https://semver.org/). A release is a tag, and only the owner
of the repository pushes it. The decision is recorded in
[ADR 0034](../decisions/0034-a-release-is-a-tag-pushed-by-the-owner.md), amended by [ADR
0047](../decisions/0047-a-release-tag-has-no-v.md): the tag is `X.Y.Z`, without a `v`.

## How a release happens

1. Pull requests are squash-merged into `main` with [Conventional Commit titles](workflow.md).
   `main` is always releasable.
2. When the owner wants to ship, they tag a commit of `main` and push the tag:

   ```sh
   git switch main && git pull
   git tag 1.0.1
   git push origin 1.0.1
   ```

3. The `Release` workflow checks the tag (its name, who pushed it, that it is on `main`), builds
   and publishes the seven images, builds the two Linux archives, the AppImage of the desktop
   application and the parts of three engines, then creates the GitHub release with these files
   attached. Its notes are generated
   from the pull requests merged since the previous tag.

Nothing else creates a version: no bot, no release pull request, no button. The tag is pushed
with git, as above, never made in GitHub's interface: there, "Draft a new release" with a new tag
starts nothing while it is a draft, and publishing it creates the tag and shows the release before
its images and archives exist.

The release step (`scripts/publish-release.sh`) can be run again. It creates the release as a
draft, attaches the archives, then publishes it, so a run that stops halfway leaves a draft that
the next attempt completes and publishes. If a release of the tag already exists, for example one
published by hand by mistake, the workflow keeps its text and its draft state and attaches the
archives it lacks; its notes are then not generated. An archive already attached with the same
content is skipped, and one with other content stops the run: a published download is never
replaced. `task lint:workflows` tries the script against a stub of `gh`.

### Publishing the release of an existing tag

A tag runs the workflow file of the commit it points to. A tag pushed before a fix of the
workflow, or that the workflow did not listen to, publishes nothing. To publish it, the owner
opens the Actions tab, chooses **Release**, then **Run workflow** from `main`, and gives the name
of the tag, for example `1.0.1`. The run builds the code of that tag with the workflow of `main`
and applies the same checks: the person who runs it must be the owner, and the tag must be on
`main`. A release of that tag made by hand keeps its text and receives its archives.

The run also builds and pushes the seven images of that tag. If the tag is a plain release older
than the newest one, the image tags `X.Y` and `latest` move back to it. To put them back, run the
`Images` workflow by hand on the newest release of that `X.Y` line, then on the newest release of
all if it is another one. Check as well which release GitHub shows as **Latest**: the workflow
leaves that choice to GitHub.

### Once, after the first release: make the images public

GitHub publishes a new container package as private, and nothing in the workflows can change
that. Until a package is public, pulling it fails with `denied` for anyone who is not logged in to
`ghcr.io`. The demo (`compose.yaml` alone) pulls only `glaise3d`; the real workers
(`-f compose.gpu.yaml`) also pull the six `glaise3d-worker-image`, `-shape`, `-judge`, `-rig`,
`-animation` and `-assembly`. After the first release that pushes them, the owner opens each of
the seven from the Packages tab of their profile, then Package settings → Danger Zone → Change
visibility → Public.

To check, from a machine logged out of `ghcr.io`, pull the exact version that was published (a
first pre-release has no `latest`), for example `1.0.0-rc.1`:

```sh
docker logout ghcr.io
docker pull ghcr.io/acrend/glaise3d:1.0.0-rc.1
docker pull ghcr.io/acrend/glaise3d-worker-image:1.0.0-rc.1
```

and the same for the five other workers. The visibility stays: later releases need nothing.

## Who may tag

Only the owner. The ruleset in `.github/rulesets/tags.json` forbids creating, moving and deleting
any tag to everyone but the repository administrator; it is imported once in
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

- A suffix marks a pre-release: `1.0.0-rc.1`. Its images are tagged `1.0.0-rc.1` only, with no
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
- The desktop application for Linux, `Glaise3D-X.Y.Z-x86_64.AppImage` with its `.sha256`: the
  window around the files of the `x86_64` archive of the same release
  ([ADR 0058](../decisions/0058-the-desktop-application-is-a-window-around-the-interface.md)). Its
  window is driven on a virtual screen and the file is started on clean Ubuntu, Debian and Fedora
  systems before the release is created (`task test:appimage`).
- The parts of the shape, rig and animation engines, `glaise3d-engine-<worker>-X.Y.Z.tar.gz`
  with their `.sha256`: what the images of those workers hold beyond what uv installs from the
  locks (CUDA extensions compiled for the image, the code of the models), taken from the images
  just published (`task package:engine-parts`). The installer of an engine of that version fetches
  them from the release
  ([ADR 0063](../decisions/0063-an-engine-is-a-folder-installed-by-uv-from-the-locks-of-the-package.md)).

The images are built by the reusable `Images` workflow (`.github/workflows/images.yml`) from the
tagged commit, before the release is created: a published release always has its images. The
workflow can also be started by hand from the Actions tab, with a tag, to publish the images of an
existing release again. Done on an older plain release, that moves `X.Y` and `latest` back to it:
run it again on the newest release of that `X.Y` line, then on the newest release of all if it is
another one. `compose.yaml` and `compose.gpu.yaml` pull `latest` unless `GLAISE_VERSION` names a
release.

If one image fails to build, no release is created: run the failed jobs again from the Actions
tab, the tag does not need to be pushed again.

## The nvdiffrast wheel

nvdiffrast's licence allows research and evaluation only, so it is never in an image. The shape
worker downloads its wheel from a release of its own when the user accepts that licence in the
Models window ([ADR 0057](../decisions/0057-nvdiffrast-is-downloaded-like-a-model.md)). The worker
pins the address and the SHA-256 of that file in `workers/shape/src/glaise_shape/nvdiff.py`; the
wheel is compiled against the shape image's PyTorch, so a new one is needed only when
`workers/shape/uv.lock` moves PyTorch (a unit test fails then).

1. Build it: `task build:nvdiffrast-wheel`. It writes the wheel and `LICENSE.txt`, its licence,
   to `data/dist/nvdiffrast/`, and prints the wheel's size and SHA-256.
2. Pin it: in `nvdiff.py`, `BUILT_FOR_TORCH`, `RELEASE`, the SHA-256 and the size; a pull request
   as usual.
3. Publish it, as the owner, the very file whose SHA-256 is pinned, with its licence beside it:

   ```sh
   gh release create nvdiffrast-0.4.0-torch2.11.0-cu128 --target <commit of the latest release> \
     --prerelease --latest=false --title "nvdiffrast 0.4.0 for PyTorch 2.11.0 (CUDA 12.8)" \
     --notes "NVIDIA's nvdiffrast, compiled for the shape worker. NVIDIA Source Code License: \
   research and evaluation only (LICENSE.txt). Downloaded by the worker when the user accepts it." \
     data/dist/nvdiffrast/nvdiffrast-0.4.0-cp312-cp312-linux_x86_64.whl \
     data/dist/nvdiffrast/LICENSE.txt
   ```

   The tag names the wheel, not a version of the application: the release workflow does not
   start for it. Placing it on the commit of the latest release of the application keeps the
   notes of the next one, which GitHub writes from the previous release, as they would be. A
   pre-release that is not the latest one does not change what `latest` downloads.

A pull request that pins a wheel not yet published leaves the rasteriser failing to download, with
a message that says so, until step 3 is done. Before that, a worker can be given the file
directly: put it in the models volume and set `GLAISE_NVDIFFRAST_URL` to its path in the container
and `GLAISE_NVDIFFRAST_SHA256` to its SHA-256.
