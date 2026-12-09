---
title: "ADR 0059: On Windows the real workers run in a WSL 2 distribution of their own"
description: The Windows application keeps its native window and demo; the real workers run unchanged, as the Linux application, inside a WSL 2 distribution that Glaise3D imports and owns. No Docker, no worker ported to Windows. Not tried on Windows yet; the record lists what must be shown first.
sidebar:
  label: "0059 Windows through WSL 2"
---

**Status:** Proposed · **Date:** 2026-12-08

Depends on [ADR 0058](0058-the-desktop-application-is-a-window-around-the-interface.md), also
proposed, which gives Windows a native window and a native demo and leaves the real workers there
as "a decision of their own". This is that decision: a fourth track beside the three of the
[native packages plan](../architecture/native-packages.md), for after its Linux step 3.

## Context

The real workers are Python and CUDA. Their compiled parts are built and tested for Linux:
Windows builds of flash-attn and of the TRELLIS.2 extensions exist, made by their communities,
and nothing here has qualified them for the versions the workers pin. On Linux the plan is to
run the workers without Docker, each from an engine that the application installs with uv (steps
3 and 4 of the plan).

WSL 2 is the Linux that Windows ships: a real Linux kernel in a light virtual machine, which the
Windows NVIDIA driver shares the card with. Workers have run there: the measures of
[ADR 0050](0050-networks-visit-the-gpu-one-way.md) and of the hardware guide were taken on one
RTX 5060 Laptop under WSL 2. Two costs were seen on it. Copies from the GPU back to pageable RAM
ran at 0.9 GB/s against 12 GB/s the other way; ADR 0050 keeps the weights from being copied
back. And the virtual machine is capped at half of the RAM unless a setting says otherwise: on
that machine the cap had to be raised for the jobs to fit.

**Nothing below was run on Windows for this record.** What it says of WSL 2 comes from
Microsoft's documentation and from those earlier runs. It is a direction to accept or refuse; the
section "Shown before it is built" lists what a real machine must prove before any code.

## Decision

- **On Windows, the real workers run inside a WSL 2 distribution that belongs to Glaise3D.** The
  application imports it for the signed-in user from a root file system published with the
  release (`wsl --import`, version 2 asked for), under a name of its own. It never uses, nor
  changes, a distribution the user already has.
- **Inside it runs the Linux application, unchanged**: the same control plane, the same launcher
  started directly (no systemd), the same engines installed by uv, the same models, under a user
  that is not root. Windows gets no worker of its own, and a fix made for Linux is made for
  Windows.
- **The distribution is small and ours to maintain**: a maintained `x86_64` base, the Linux
  application, nothing else. It ships no NVIDIA driver: the card and `nvidia-smi` come from the
  libraries WSL provides, the CUDA libraries from each engine.
- **The window stays native** (ADR 0058). In demo mode it starts the native `glaise.exe`. In
  real mode it starts `glaise` inside the distribution through `wsl.exe`, bound to `127.0.0.1`,
  and loads it at the Windows loopback address, to which WSL 2 forwards. The window must still
  show only the control plane it started: the file in which that one says where it listens is
  read across the boundary, and the answer at the Windows address is checked to be its own,
  since a Windows program may hold the same port.
- **Stopped like everywhere else**: closing the pipe given through `wsl.exe` as standard input.
  If that does not stop it in time, the application ends its own distribution
  (`wsl --terminate`), and only that one.
- **The library, the models and the engines live inside the distribution**, on its virtual disk.
  Not on a Windows folder mounted in Linux, where every file access crosses the virtual machine.
  The folder that holds the disk is chosen before the import, from the interface of the demo,
  with the room it needs said first: the plan counts about 75 GB of engines before its step 4
  and 44 GB of models.
- **A new release updates the application inside the distribution and keeps what is there.** It
  never removes the distribution to import a new one: that would delete the library, the models
  and the engines.
- **WSL 2 itself is provided by the user.** Turning it on needs an administrator, and a restart
  when Windows asks; after that the application imports and runs its distribution without
  rights of its own. It detects what is missing, says so in plain words with the official
  command, and keeps the demo available. It never raises its own rights.
- **The application does not change the settings of WSL without being asked.** The memory cap
  is one setting for every distribution of the user (`.wslconfig`), applied when WSL restarts.
  The application shows the budget it detected and what to change; it writes the file only on a
  click that says what will be written.
- **Shipped as experimental until the list below has passed on real machines**: nothing in CI
  runs WSL 2 with a GPU.

### Shown before it is built

On a Windows machine with an NVIDIA card, by hand, with the Linux application of step 3:

1. A standard user imports the distribution and a real job runs to its end from a native window.
2. The free memory of the card is read correctly inside (`nvidia-smi` as WSL provides it).
3. The ready file and the stop by the pipe hold through `wsl.exe`; closing the window, and
   killing it, leave no `glaise` and no worker.
4. The loopback forwarding in the two network modes of WSL (NAT and mirrored), and what happens
   when a Windows program already holds the port.
5. A first download of engines and models with a proxy or a VPN in the way, and after the
   machine slept: the errors of WSL, of the card, of the network and of the clock are told apart.
6. An update of the application with a library in place, and one that is interrupted.

This list also fixes what is supported: the Windows versions (the proposal is Windows 11 and
Windows 10 22H2, `x86_64`, with the current WSL), the oldest NVIDIA driver, the network modes.
Who runs it is an open question for the owner: no such machine was at hand.

## Consequences

- No worker is ported, and the Linux path of the plan is the only one to finish. This decision
  can only be carried out after its step 3. Whether step 4, which shrinks the engines, must come
  before Windows users are asked for that much disk is the owner's to say.
- A release gains one file: the root file system, without engines nor models. It must stay
  under the 2 GiB a release file may hold.
- The workers listen on loopback addresses inside the distribution, and WSL forwards those to
  Windows as well: they are reachable from this machine and no further, as on Linux
  ([ADR 0043](0043-a-worker-answers-only-the-control-plane.md)). To be confirmed in both network
  modes.
- The files of the library are not in a Windows folder. They are reached from the interface
  (downloads) and from the Explorer under `\\wsl.localhost\`. Uninstalling keeps the
  distribution unless the user confirms that the library, the models and the engines go with it.
- The virtual disk grows with the models, up to the room left on the Windows disk, and does not
  give the room back by itself when they are deleted.
- The costs of WSL 2 stay: the RAM cap, and what was measured on that laptop.
- Once `glaise` has ended, the virtual machine is stopped by WSL, not by the application, and
  only when no other distribution uses it.
- Where WSL 2 cannot run (a Windows too old, virtualisation off, a company policy), the user
  keeps the demo, and the mode that opens another machine if it is built one day.

## Alternatives considered

- **The published images in Docker** (track W1), through Docker Desktop or a Docker Engine
  installed in WSL 2. It reuses what exists, has not been tried with the GPU either, and stays
  worth a guide page. As the product it makes every user install and keep a container stack,
  which ADR 0037 removes on Linux, and Docker Desktop is not free for every company.
- **Native Windows workers** (track W3). Everything without a virtual machine, and the files in
  a Windows folder. But a Windows stack would have to be qualified, packaged and kept working
  for the pinned versions of each worker. It stays a measure to take if testers say WSL 2 is
  the obstacle.
- **The user's own distribution** (their Ubuntu). Nothing to import, but its Python, its
  libraries and its state are not ours to rely on or to change.
- **The control plane on Windows, only the workers in WSL 2.** The two then share one data
  folder across the boundary: on a Windows folder the workers' files cross it, on the
  distribution's disk the control plane's files and its database do. Running both inside keeps
  the library on one side.
