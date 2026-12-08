---
title: "ADR 0059: On Windows the real workers run in a WSL 2 distribution of their own"
description: The Windows application keeps its native window and demo; the real workers run unchanged, as the Linux application, inside a WSL 2 distribution that Glaise3D imports and owns. No Docker Desktop, no worker ported to Windows.
sidebar:
  label: "0059 Windows through WSL 2"
---

**Status:** Proposed · **Date:** 2026-12-08

Follows [ADR 0058](0058-the-desktop-application-is-a-window-around-the-interface.md), which gives
Windows a window and a demo and leaves the real workers there as "a decision of their own". This
is that decision. It chooses among the Windows tracks of the
[native packages plan](../architecture/native-packages.md).

## Context

The real workers are Python and CUDA, with parts that are built for Linux only today: the
compiled extensions of TRELLIS.2 and flash-attn have no maintained Windows build. On Linux the
plan is to run the workers without Docker, each from an engine that the application installs with
uv (steps 3 and 4 of the plan).

WSL 2 is the Linux that Windows ships: a real Linux kernel in a light virtual machine, with the
NVIDIA card passed through by the Windows driver. The workers have run there: the measures of
[ADR 0050](0050-networks-visit-the-gpu-one-way.md) and of the hardware guide were taken on an
RTX 5060 Laptop under WSL 2. Two costs were seen: copies from the GPU back to RAM ran at 0.9 GB/s
against 12 GB/s the other way, which ADR 0050 removed from the pipelines, and the virtual machine
gets half of the RAM unless a setting says otherwise.

No machine with Windows was at hand for this record: nothing below was run for it. What it says
of WSL 2 comes from Microsoft's documentation and from those earlier runs, and the first task
after its acceptance is to try the path by hand on a real machine before any code is written.

## Decision

- **On Windows, the real workers run inside a WSL 2 distribution that belongs to Glaise3D.** The
  application imports it from a root file system published with the release (`wsl --import`),
  under a name of its own. It never uses, nor changes, a distribution the user already has.
- **Inside it runs the Linux application, unchanged**: the same control plane, the same launcher,
  the same engines installed by uv, the same models. Windows gets no worker of its own, and a
  fix made for Linux is made for Windows.
- **The window stays native** (ADR 0058). In demo mode it starts the native `glaise.exe`, as
  decided there. In real mode it starts `glaise` inside the distribution through `wsl.exe` and
  loads it at the loopback address, which WSL 2 forwards. The two contracts of the shell (the
  control plane stops when its standard input closes, and says in a file where it listens) are
  used through `wsl.exe`; that they hold across it is the first thing to verify.
- **The library, the models and the engines live inside the distribution**, on its own virtual
  disk, placed in the data folder the user chose (the models weigh tens of gigabytes). Not on a
  Windows folder mounted in Linux: every file access there crosses the virtual machine, which is
  far slower.
- **WSL 2 itself is installed by the user**, once: it needs an administrator and a restart. The
  application detects that it is missing or too old, says so in plain words with the official
  command, and offers the demo meanwhile. It does not raise its own rights.
- **The application does not change the settings of WSL without being asked.** The memory limit
  is one setting for every distribution of the user (`.wslconfig`). The application shows the
  budget it detected and what to change to raise it; writing the file for the user is done only
  on a click that says what will be written.
- **Shipped as experimental until it has been tested on real machines**: nothing in CI can run
  WSL 2 with a GPU.

## Consequences

- No worker is ported, and the Linux path of the plan is the only one to finish. This decision
  can only be carried out after it: there is nothing to import before the Linux application runs
  its real workers without Docker.
- A release gains one file: the root file system, without engines nor models, built in CI from
  the Linux package. It must stay under the 2 GiB a release file may hold.
- The files of the library are not in a Windows folder. They are reached from the interface
  (downloads), and from the Explorer under `\\wsl.localhost\`. Removing the distribution removes
  the library, the models and the engines: uninstalling must say it and ask.
- The virtual disk grows with the models and does not shrink by itself when they are deleted.
- The known costs of WSL 2 stay: half of the RAM by default, slower copies from the GPU to RAM.
  The memory budget is detected inside the distribution, as it was in those runs.
- Closing the window must leave nothing running: once `glaise` has ended, WSL stops the virtual
  machine by itself after a while if no other distribution is in use. To be checked.
- Windows users without administrator rights, or on a machine where virtualisation is switched
  off, get the demo only, and the mode that opens another machine if it is built one day.

## Alternatives considered

- **Docker Desktop and the published images** (track W1). It works with what exists and stays
  worth a guide page. As the product it asks every user to install and run Docker Desktop, whose
  licence is not free for every company, which is the dependency ADR 0037 removes on Linux.
- **Native Windows workers** (track W3). Everything without a virtual machine, and the files in
  a Windows folder. But each worker has to be ported and kept working: PyTorch, bitsandbytes,
  llama.cpp and Blender as a module exist for Windows, flash-attn and the TRELLIS.2 extensions
  do not. It stays a measure to take if testers say WSL 2 is the obstacle.
- **The user's own distribution** (their Ubuntu). Nothing to import, but its Python, its
  libraries and its state are not ours to rely on or to change.
- **The control plane on Windows, only the workers in WSL 2.** The plan had it as track W2 with
  the workers elsewhere. Both sides must then see the same data folder, files being passed by
  path and not over HTTP, which puts the library back on the slow mounted folder or needs path
  translation in every message. Running the whole Linux application inside avoids both.
