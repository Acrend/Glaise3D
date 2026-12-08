---
title: "ADR 0057: nvdiffrast is downloaded like a model, from a GitHub release"
description: The published images stay free of nvdiffrast; its wheel, compiled once against the shape image's PyTorch, is published as a GitHub release asset pinned by its SHA-256, and the shape worker downloads it from the Models window when the user accepts its licence.
sidebar:
  label: "0057 nvdiffrast downloaded"
---

**Status:** Proposed · **Date:** 2026-12-08

Amends [ADR 0039](0039-nvdiffrast-may-be-added-by-who-builds-the-worker.md): decision 2 gains a
second way to get nvdiffrast, and the alternative "install it at run time, when the user agrees",
rejected there, is taken in another form. Decisions 1, 3, 4 and 5 of ADR 0039 are unchanged.

## Context

Since ADR 0039, nvdiffrast exists only in a shape worker built from the sources with
`GLAISE_NVDIFFRAST=1`. Most people run the published images, which ADR 0039 keeps free of it, so
they never see the choice. On 2026-12-08 the owner asked for nvdiffrast to reach them "like a
model": downloaded from the Models window when the user accepts its licence, with that licence
shown, the published images staying as they are.

ADR 0039 rejected installing it at run time because nvdiffrast is compiled against CUDA and
PyTorch and the run image has no compiler for that. A wheel compiled beforehand answers that: the
image's build already compiles nvdiffrast's wheel, in the stage that compiles the other
extensions, against the PyTorch of the shape worker's lock file. Built on its own
(`task build:nvdiffrast-wheel`, 2026-12-08):

| | |
| --- | --- |
| File | `nvdiffrast-0.4.0-cp312-cp312-linux_x86_64.whl`, release 0.4.0 at the commit ADR 0039 pinned |
| Size | 17,263,253 bytes; 46 MiB unpacked, almost all of it the compiled extension (kernels for RTX 30, 40 and 50 cards) |
| SHA-256 | `fb80063e2d87650fdac19dc81920c2f6bdc46a99874ac19f52c07deaf670fa0e` |
| Links against | `libc10`, `libtorch_cpu`, `libtorch_python`, `libc10_cuda` and `libcudart.so.12`, found in the process once PyTorch is imported: it loads only with PyTorch 2.11.0+cu128 and Python 3.12, those of the image |

Downloaded from a path, checked, unpacked into a folder of the models volume and put on Python's
path by the code this record adds, it was imported by the Python and PyTorch of a shape image built
from the sources without nvdiffrast (no GPU), its own `__version__`, which reads the wheel's
metadata, included. A compiled extension cannot be imported
from inside the zip, hence the folder.

Its licence, the NVIDIA Source Code License (a copy is in the wheel), allows redistribution under
that licence with a complete copy of it and the notices kept (section 3.1), and use "for research
or evaluation purposes only and not for any direct or indirect monetary gain" (section 3.3).
Publishing the wheel beside its licence is what section 3.1 allows; section 3.3 is for each user
to accept, which is what the Models window asks before a download (as for UltraTex, ADR 0049).

The worker SDK downloads repositories of the Hugging Face Hub only. Where the wheel is published is
the question this record answers.

## Options

1. **A Hugging Face repository of the owner** holding the wheel and its licence, declared as any
   model's repository at a pinned revision.
2. **A GitHub release of this repository**, the wheel and its licence as its assets, declared by
   address and SHA-256: a second kind of source in the SDK.
3. **Keep ADR 0039 as it is**: only who builds the worker gets nvdiffrast. Refused by the owner.
4. **nvdiffrast in the published image, asked for at first use.** Rejected by ADR 0039 for a
   reason that holds: the image would no longer be "everything here may be used commercially".

| | 1. Hugging Face | 2. GitHub release |
| --- | --- | --- |
| Integrity | A pinned revision names the files; the SDK checks their sizes, not their content, so a SHA-256 check would be added anyway | The SHA-256 is pinned in the worker and checked before anything is unpacked |
| Who publishes | The owner's Hugging Face account: uploaded by hand, or by a workflow holding a write token to that account, a long-lived secret | The owner creates the release (only the owner may create a tag here) and attaches two files: `gh release create`, no secret |
| Address known before publishing | No: the repository belongs to an account this pull request cannot name | Yes: the repository and the tag are this project's, and the SHA-256 of the wheel built for it is pinned, so publishing that very file is the last step |
| What changes in the SDK | Nothing for the download; an unpacking step, and a way to point at a local file for tests and before publishing | A module of its own (`archives.py`, standard library only), which unpacks too and reads `file://` addresses and paths |
| What changes in the protocol | Nothing | Nothing: sources stay inside the worker; the control plane and the interface see a model with a size, a file state and a licence, as for any other |
| When PyTorch moves in the lock | A new wheel, a new revision to pin | A new wheel, a new release, a new SHA-256 to pin |
| Mirrors, machines without internet | `HF_ENDPOINT`, and the Hub's offline mode | `GLAISE_NVDIFFRAST_URL` and `GLAISE_NVDIFFRAST_SHA256`: a mirror's address, or a path inside the container |
| Fits what exists | Every model comes from the Hub | The natten wheel is already taken from a GitHub release by its SHA-256 (`docker/workers/shape.Dockerfile`), and the Linux archive is published as release assets |

## Decision

Option 2.

1. **The published images do not change.** They are built without nvdiffrast (ADR 0039, decision
   1); the release workflow never builds the wheel.
2. **The wheel is built once per PyTorch of the shape image.** `task build:nvdiffrast-wheel` builds
   the stage `nvdiffrast-wheel` of `docker/workers/shape.Dockerfile` (the extensions stage with
   `WITH_NVDIFFRAST=1`, so the same lock file and compiler settings as the image) into
   `data/dist/nvdiffrast/`, with a copy of its licence beside it, and prints its size and
   SHA-256. The owner publishes both files as the assets of a release of their own, tagged
   `nvdiffrast-<version>-torch<version>-<cuda>`, marked as a pre-release and never as the latest
   release: the application's releases keep only what may be used commercially.
3. **The SDK gets a second source of files: `Archive`**, a zip archive at an address, with its
   SHA-256 and size. `archives.ensure` downloads it into the models volume (resuming an
   interrupted download with an HTTP range), deletes it unless its SHA-256 matches, unpacks it
   into a folder of its own and marks the folder with that SHA-256. A model declares archives or
   repositories, not both; file state, size, download from the Models window and deletion work as
   for a repository.
4. **The shape worker declares nvdiffrast with that archive.** The Models window shows it under
   **Rasteriser**, with its licence and its 17 MiB, and asks for the user's agreement before the
   download, as for UltraTex. No job downloads it.
5. **Offered as soon as it is there.** The `rasteriser` parameter always lists `glaise` and
   `nvdiffrast`, since the schema of a task is written when the worker starts. The worker looks
   for the folder each time it chooses a rasteriser and puts it on Python's path when found, so a
   download is usable at once and a deletion withdraws it. A job that asks for nvdiffrast before
   it is there fails at its start with `model_missing`; the forms already show a model that is not
   downloaded and send the person to the Models window.
6. **Another wheel may be given**, with `GLAISE_NVDIFFRAST_URL` (an address, or a path inside the
   container) and `GLAISE_NVDIFFRAST_SHA256`, both or neither: a mirror, or a wheel built on the
   machine before the release exists. The check is the same.
7. **`GLAISE_NVDIFFRAST=1` stays.** A worker built with it declares nvdiffrast without an archive,
   as before: nothing to download or delete. It costs one test of whether the package is in the
   image, and the owner's own builds keep working.
8. **A PyTorch update needs a new wheel.** The worker names the PyTorch its wheel was built for,
   and a unit test compares it with the lock file: moving PyTorch fails the tests until the wheel
   is built again, published and pinned (the steps are in
   [Releases](../contributing/releases.md)).

## Consequences

- Anyone with the published images can use nvdiffrast after one click and an agreement: 17 MiB to
  download, no build. What it draws is marked non-commercial as before (ADR 0039, decision 5).
- This project now distributes a binary under a non-commercial licence, separately from its
  images, with that licence, as the licence allows. The images and the application's releases
  stay as ADR 0017 wanted them.
- The release with the wheel is made by hand by the owner, once per PyTorch of the shape image: a
  few times a year. A workflow could build it on a hosted runner from the registry's build cache;
  none is added while it is that rare.
- The wheel works on x86_64 with the image's Python, PyTorch and CUDA, on the three GPU
  generations the image targets, as the image itself. It is loaded from the models volume, which
  therefore must allow running code: a `GLAISE_MODELS_DIR` on a file system mounted `noexec` would
  refuse it.
- The SDK has a second kind of source, which other workers may use for files published outside
  the Hub. It reads `file://` addresses and paths, which the tests use without a network.
- Not yet run: the downloaded wheel drawing on a GPU through the worker. The same commit, compiled
  by the same stage against the same PyTorch and installed in the image, is what the
  [hardware](../guide/hardware.md) page measured; what differs is only where it is imported from,
  which was checked in the image without a GPU.

## Alternatives considered

- **A Hugging Face repository** (option 1): as good on integrity once a SHA-256 is added, but it
  needs an account this project does not own and, to be automated, a write token to it as a
  secret; its address cannot be written in the code before it exists.
- **Compile nvdiffrast in the worker when the user agrees**: the run image would need the CUDA
  compiler and headers, several gigabytes, for one optional extension.
- **Attach the wheel to every release of the application**: it would be built again at every
  release, its SHA-256 would be known only after the tag, and the application's release would
  carry a non-commercial file.
- **Install it with pip into the worker's environment**: the image's file system is read-only, and
  a package installed there would be lost at the next start; the models volume is the place that
  lasts.
