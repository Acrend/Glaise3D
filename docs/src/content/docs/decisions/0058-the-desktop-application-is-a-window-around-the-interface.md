---
title: "ADR 0058: The desktop application is a window around the interface"
description: The desktop application is a thin Electron shell that starts the control plane as a separate process and shows the interface it serves; measured against Tauri 2 on the three.js viewer, with what was not measured turned into checks of the package.
sidebar:
  label: "0058 Desktop window"
---

**Status:** Proposed · **Date:** 2026-12-08

Amends [ADR 0037](0037-linux-packages-come-first-and-stay-small.md) on two points, both named
under "Consequences": the AppImage carries a window and is no longer small, and it may ship in
demo mode before the real workers start without Docker. The rest of ADR 0037 stands: engines and
models are fetched, never bundled.

## Context

The owner wants one file to download, an AppImage on Linux and an installer on Windows, that opens
Glaise3D in a window of its own, as ComfyUI Desktop does: no Docker, no terminal, no browser to
open by hand. ADR 0037 had left that window for later and named Tauri as an example.

The interface already exists and is served by the control plane; its centre is a three.js viewer
(WebGL2). So the choice of a shell is mostly the choice of the web engine that draws that viewer:

- **Electron** carries its own Chromium, the same on Linux and on Windows.
- **Tauri 2** uses the engine of the system: WebView2 (Chromium, installed and patched by
  Microsoft) on Windows, WebKitGTK on Linux, which has a record of trouble with WebGL on NVIDIA
  cards under Wayland. That record had to be measured, not assumed.

A shell of either kind needs two things from the control plane, both written and waiting in open
pull requests, not merged: one command that starts the demo and looks after its workers
(`glaise serve --launch demo`), and a way to stop it by closing a pipe
(`--stop-when-stdin-closes`), which is the only clean stop Windows offers. This record depends on
them.

### What was measured

Two throwaway prototypes, each one window on the same demo (simulated workers), driven by the same
in-page script: run a demo job to its 3D model, probe WebGL, orbit the camera for ten seconds,
switch the four display modes and read the pixels drawn. Versions: Electron 45.6.1 (Chromium 156)
and Tauri 2.13.0 with WebKitGTK 2.52.6.

Machine: Fedora, GNOME on Wayland, RTX 5090 (driver 620.73.04), a 240 Hz screen. Each shell ran in
an Ubuntu 24.04 container given the GPU and the display: the kernel, the driver and the desktop
are Fedora's, the libraries around each shell Ubuntu's. **Nothing ran outside a container, and
nothing ran on Windows.** "X11" below is XWayland.

| Measure | Electron | Tauri 2 (WebKitGTK) |
| --- | --- | --- |
| Viewer draws the model on the NVIDIA GPU, Wayland and X11 | yes, both | yes, both |
| Textured, colour, clay, wireframe each draw | yes, both | yes, both |
| Demo job, from the click to the 3D model | 6.2 s Wayland, 5.8 s X11 | 6.0 s Wayland, 6.1 s X11 |
| Animation callbacks per second while orbiting, 240 Hz screen (each one drew the viewer) | 234 Wayland, 235 X11 | 62 on both: WebKitGTK paced itself with a 60 Hz timer |
| Longest gap between two callbacks | 33 ms Wayland (8 ms in a second run), 17 ms X11 | 17 ms on both |
| Errors, policy violations and failed requests seen by the page, in those four runs | none | none |
| Picture given to the file input, and dropped on the page (both simulated in the page) | works; 0.3 s X11, 1.3 s Wayland | works; 0.2 s |
| Memory at rest, model shown, summed over the shell's processes (proportional / resident) | 550 / 921 MiB Wayland, 573 / 941 MiB X11, 6 processes | 565 / 820 MiB Wayland, 565 / 823 MiB X11, 3 processes |
| Download of a file built in the page, with no code for it in the shell | the shell is told (`will-download`) and the bytes arrive; no file was saved and no dialog was seen | no file, no dialog, nothing seen; the prototype sets no download handler |
| No GPU (Xvfb, Mesa llvmpipe) | the viewer shows its "cannot show 3D" message: Chromium refuses WebGL there. With `--ignore-gpu-blocklist` it draws, 60 per second, 587 MiB | draws with no switch, 60 per second, 731 MiB |
| AppImage of the prototype | 120 MiB; its runtime needs `libfuse.so.2` on the system | 78 MiB, WebKitGTK and GStreamer inside (201 libraries); a static runtime, no such need |

Read with these limits:

- **One failure was the container's, not an engine's.** On Wayland both shells lost the GPU
  (Electron fell back to software rendering and refused WebGL, WebKitGTK handed out a WebGL
  context that did not work) until the NVIDIA GBM backend file, which the container toolkit
  leaves out, was mounted from the host. Without that file WebKitGTK also drew correctly with
  `WEBKIT_DISABLE_DMABUF_RENDERER=1`, at 80 callbacks per second: its 60 Hz pace belongs to the
  configuration measured, not to the engine.
- **The frame rate is the count of animation callbacks**, not of frames shown; time on the GPU
  and video memory were not measured, and the model is the small one of the demo.
- **Chromium's own sandbox did not run**: Docker refuses the namespaces it needs, so every
  Electron run had `--no-sandbox`.
- **Neither AppImage was started.** Their sizes and contents are known, nothing more.
- **The file chooser, the save dialog and a real drag from the desktop were not driven.**
- Electron ran with an explicit `--ozone-platform`; with `XDG_SESSION_TYPE=wayland` set, as a
  desktop session sets it, it chose Wayland by itself.
- Electron's own log, which Tauri has no equivalent of, showed three cache misses on the fonts
  and one three.js warning; their effect on the page was not looked at.
- One Tauri run hung on a WebDriver call and went through when repeated; cause not looked for.

So the measure does not disqualify WebKitGTK: on this machine it drew the viewer correctly, with
as much memory and a smaller package. The decision below rests on what each shell costs to keep
working, and says so.

## Decision

- **The desktop application is a window around the interface, and nothing more.** The interface
  stays the Svelte application the control plane serves; the shell holds no screen of its own
  besides an error page. What a user needs at first start (choosing the data folder, installing
  engines, readable errors) is built in the interface, so that the browser and the window behave
  the same.
- **The shell is Electron.** One engine, at a version the project chooses, draws the viewer on
  Linux and on Windows; it is of the family the browser tests of the application already run on
  (Chrome). With Tauri there are two engines, and the Linux one is a WebKitGTK the project would
  bundle and keep working on every distribution, which nothing in the repository tests today.
  Electron is also Node, which the repository already builds and lints, and it is the choice of
  the application the owner gave as the model. The higher frame rate was measured in one
  configuration and is not what decides.
- **The control plane stays a separate process.** The shell starts the `glaise` executable of the
  package (`glaise serve --launch … --stop-when-stdin-closes`, a pipe as its standard input) and
  shows the interface it serves. On Linux it is the executable the archive holds. Closing the window
  closes the pipe; the control plane stops its workers and ends. A control plane that ends by
  itself while the window is open is replaced by the error page, not started again in silence.
- **The window shows only the control plane it started.** The control plane itself says when it
  listens and where; the shell loads that address and no other. An answer on a port is not
  enough: another Glaise3D, such as the demo of the archive, may be the one that answers.
- **The window is closed around the interface.** `contextIsolation` and `sandbox` on, no Node
  integration, no preload unless one becomes necessary; navigation refused outside the control
  plane's address; new windows refused; permission requests refused unless the interface is shown
  to need one; a link to another site goes to the system's browser, and only if it is `http` or
  `https`. Nothing changes in the access gate
  ([ADR 0027](0027-one-token-opens-the-application-to-another-machine.md)) nor in the names
  served ([ADR 0041](0041-without-a-token-only-the-names-of-this-machine-are-served.md)): the
  control plane listens on `127.0.0.1` only, and the page keeps the Content-Security-Policy of
  [ADR 0044](0044-the-interface-is-served-with-a-content-security-policy.md).
- **The shell does six things**: start and stop `glaise`; open the window; keep one instance (a
  second start brings the window forward); show an error page with the path of the logs; hand
  links to other sites to the system's browser; ask where to save a download.
- **Where its state lives.** The library: `$XDG_DATA_HOME/glaise3d` on Linux
  (`~/.local/share/glaise3d`), `%LOCALAPPDATA%\Glaise3D` on Windows, or the folder chosen at first
  start; the demo keeps a folder of its own, as today. Logs in the `logs` folder of the library.
  The port is 7900, or the next free one, then remembered: the interface keeps its settings per
  address, and a port drawn at each start would lose them.
- **Packages**: an AppImage for `x86_64` Linux and a per-user installer for `x86_64` Windows 10
  and 11, built in containers and in CI, attached to the release beside the archives, which stay
  for both architectures. The code lives in a new `desktop/` folder.
- **First scope: the demo.** Both packages first start the simulated workers. The real workers
  follow on Linux when they start without Docker (steps 3 and 4 of the
  [plan](../architecture/native-packages.md)); on Windows they are a decision of their own.
- **First version: unsigned, and no automatic update**, which makes it a version for testers on
  Windows: SmartScreen warns, and Smart App Control or a company policy may refuse to run it. The
  window may say that a newer release exists; it downloads nothing. Signing and updating are the
  owner's to decide.

### Checked on the package before it is released

What the spike could not see is not assumed. Each point is a check of the real package, and one
that fails comes back to the owner before a release, not after:

1. The AppImage starts for an ordinary user on a stock Ubuntu 24.04, **outside a container, with
   Chromium's sandbox running**. Ubuntu 24.04 restricts through AppArmor the user namespaces that
   sandbox needs, and a package must not fall back to `--no-sandbox` without saying so.
2. It starts on a system without the FUSE 2 library, which Ubuntu 24.04 does not install by
   default.
3. The viewer draws on the GPU outside a container, on Wayland and on X11.
4. An export built in the interface ends as a file where the save dialog said; a picture comes in
   through the file chooser and through a real drag.
5. Closing the window, and killing the shell, leave no process.
6. On Windows: install, start, a demo job, stop and uninstall, on a real machine; CI alone is not
   that proof.

The oldest Linux systems supported are named with the first package, from what these checks ran
on.

## Consequences

- **The window package is not small.** The prototype's AppImage weighs 120 MiB before the control
  plane, the interface and the simulated workers are in it (about 7 MB today): above the "about
  100 MB" the plan gave for the whole package, and 43 MiB above the Tauri prototype. The archives
  stay the small form. This is the price of the decision, accepted with it.
- **The order of ADR 0037 changes**: the window may ship in demo mode before the real workers
  start without Docker. The AppImage that "opens the browser" in the plan becomes this one.
- **Chromium's fixes ship with the project's releases.** Electron follows Chromium and has to be
  updated often; Dependabot proposes it, but with no automatic update a user keeps the Chromium
  of the release installed. WebView2 would be patched by Windows. What limits the exposure: the
  window loads the local interface only, and every other site opens in the system's browser.
- **New dependencies**: Electron (MIT), which carries Chromium (BSD-3-Clause, with the notices of
  what Chromium includes), and electron-builder (MIT) to make the AppImage and the installer. The
  packages keep Electron's licence and Chromium's notices as files.
- **Tests.** The intent is to drive the packaged window with Playwright, whose support for
  Electron is experimental and was not tried in the spike (it used Electron's own API), and to
  run part of the existing browser tests in it. If that does not hold, the window is driven as
  the spike did, and the browser tests stay on Chrome.
- **Without a GPU** the viewer needs `--ignore-gpu-blocklist` in the one setup measured. Whether
  the window passes it, and when, is decided with the package, on real machines.
- macOS stays out: nothing here prevents an Electron build for it later.

## Alternatives considered

- **Tauri 2.** It drew the viewer correctly, with as much memory, and made a smaller AppImage
  whose runtime needs nothing of the system. Against it: two engines to keep working, and on
  Linux a bundled WebKitGTK whose behaviour from one distribution to the next was not measured
  (nor was Electron's, which is why both are checks above); a second test tool (WebDriver); a
  viewer held at 60 per second in the configuration measured. Its advantage on Windows is real:
  a small installer and an engine patched by the system. If check 1 or 2 fails for Electron
  with no acceptable answer, this is the alternative to take up again.
- **Embed the control plane in the shell** (a Rust shell linking `glaise-server`). One process
  less, but the window and the server would crash together, and the package would no longer run
  the executable that the archive runs.
- **No window: the system's browser.** It is what ADR 0037 planned first, and it stays: the
  archive starts the demo and prints the address to open. It is not what the owner asked for: a
  tab among others, no icon of its own, and nothing that stops the application when it is closed.
- **A `.deb` that depends on the system's WebKitGTK** instead of bundling an engine. One
  distribution family per package, which ADR 0037 puts after the AppImage.
