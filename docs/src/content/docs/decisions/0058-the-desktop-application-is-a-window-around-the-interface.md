---
title: "ADR 0058: The desktop application is a window around the interface"
description: The desktop application is a thin Electron shell that starts the control plane as a separate process and shows the interface it serves; measured against Tauri 2 on the three.js viewer.
sidebar:
  label: "0058 Desktop window"
---

**Status:** Proposed · **Date:** 2026-12-08

Completes [ADR 0037](0037-linux-packages-come-first-and-stay-small.md), which left "a desktop
window around the interface" for later and named Tauri as an example. Nothing of ADR 0037 changes:
the package stays small, engines and models are fetched.

## Context

The owner wants one file to download, an AppImage on Linux and an installer on Windows, that opens
Glaise3D in a window of its own, as ComfyUI Desktop does: no Docker, no terminal, no browser to
open by hand.

The interface already exists and is served by the control plane; its centre is a three.js viewer
(WebGL2). So the choice of a shell is the choice of the web engine that draws that viewer:

- **Electron** carries Chromium: the same engine on Linux and on Windows, and the one the browser
  tests of the application already run on (Playwright, Chrome).
- **Tauri 2** uses the engine of the system: WebView2 (Chromium) on Windows, WebKitGTK on Linux,
  which is known to be fragile for WebGL with NVIDIA cards and Wayland.

Two things were built since ADR 0037 that a shell needs, whichever it is: one command starts the
demo and looks after its workers (`glaise serve --launch demo`), and the control plane can be
stopped by closing a pipe (`--stop-when-stdin-closes`), on Windows too.

### What was measured

Two throwaway prototypes, each one window on the same demo (simulated workers), driven by the same
in-page script: run a demo job to its 3D model, probe WebGL, orbit the camera for ten seconds,
switch the four display modes and read the pixels drawn. Machine: Fedora, GNOME on Wayland with
XWayland, RTX 5090 (driver 620.73), a 240 Hz screen. Each shell ran in an Ubuntu 24.04 container
given the GPU and the display: the kernel, the driver and the desktop are Fedora's, the libraries
around each shell Ubuntu's. A failure was checked against the container before it was held
against an engine. Versions: Electron 45.6.1 (Chromium
156), Tauri 2.13.0 with WebKitGTK 2.52.6.

| Measure | Electron | Tauri 2 (WebKitGTK) |
| --- | --- | --- |
| Viewer draws the model on the NVIDIA GPU, Wayland and X11 | yes, both | yes, both |
| Textured, colour, clay, wireframe each draw | yes | yes |
| Frames per second while orbiting (240 Hz screen) | 234, on Wayland and on X11 | 62, on both: WebKitGTK paced itself with a 60 Hz timer |
| Longest frame during the orbit | 33 ms on Wayland (8 ms in a second run), 17 ms on X11 | 17 ms |
| Console errors, Content-Security-Policy violations | none | none |
| Picture brought through the file input, and dropped on the page (both simulated in the page) | works | works |
| Download of a file built in the page, with no code in the shell | the shell is told (`will-download`) and must say where to save | nothing happens until the shell sets a download handler |
| Memory at rest with a model shown (proportional set size, all processes) | 550 MB (6 processes) | 565 MB (3 processes) |
| No GPU (Xvfb, software rendering) | the viewer shows "cannot show 3D": Chromium refuses WebGL on a software renderer. With `--ignore-gpu-blocklist`: draws, 60 fps | draws with no switch, 60 fps |
| AppImage of the prototype | 120 MiB | 78 MiB, WebKitGTK and GStreamer bundled inside (201 libraries) |
| Driving it in tests | Playwright, already in the repository | WebKitWebDriver; one run hung on a WebDriver call and went through when repeated, cause not looked for |

What the measure does not say: neither AppImage was started; nothing ran outside a container, so
Chromium's own sandbox (refused by Docker, hence `--no-sandbox` in the runs) and the save dialog
were not seen; the 60 Hz pacing of WebKitGTK was not checked outside a container; Windows was not
measured at all. One failure was the container's and not an engine's: on Wayland both shells lost
the GPU until the NVIDIA GBM backend file, which the container toolkit leaves out, was mounted
from the host.

So WebKitGTK is not disqualified: on this machine it drew the viewer correctly. The decision
rests on the differences above and on what each shell costs to maintain.

## Decision

- **The desktop application is a window around the interface, and nothing more.** The interface
  stays the Svelte application the control plane serves; the shell holds no screen of its own
  besides an error page. What a user needs at first start (choosing the data folder, installing
  engines, readable errors) is built in the interface, so that the browser and the window behave
  the same and are tested by the same browser tests.
- **The shell is Electron.** One engine draws the viewer on Linux and on Windows, the same one
  the browser tests already run on, so a rendering bug is found once and not per platform; the
  viewer follows the display's refresh rate; Playwright drives the packaged window with the tools
  the repository has; downloads reach the shell without more code than the save dialog.
- **The control plane stays a separate process.** The shell starts the `glaise` binary of the
  package (`glaise serve --launch … --stop-when-stdin-closes`, a pipe as its standard input),
  waits for `GET /healthz`, then loads `http://127.0.0.1:<port>`. The same binary serves the
  archive, the container image and the window, and a crash of one does not take the other down.
  Closing the window closes the pipe; the control plane stops its workers and ends.
- **The shell does six things**: start and stop `glaise`; open the window; keep one instance (a
  second start brings the window forward); show an error page with the path of the logs when
  `glaise` does not start; send links to other sites to the system's browser; ask where to save a
  download.
- **The page gets no access to the machine**: `contextIsolation`, `sandbox`, no Node integration,
  no preload unless one becomes necessary, navigation refused outside the control plane's own
  address. The Content-Security-Policy of
  [ADR 0044](0044-the-interface-is-served-with-a-content-security-policy.md) applies unchanged.
- **Where its state lives.** The library: `$XDG_DATA_HOME/glaise3d` on Linux
  (`~/.local/share/glaise3d`), `%LOCALAPPDATA%\Glaise3D` on Windows, or the folder chosen at first
  start; the demo keeps a folder of its own, as today. Logs in the `logs` folder of the library.
  The control plane listens on `127.0.0.1` only, on a fixed port (7900, or the next free one,
  then remembered): the interface keeps its settings per address, and a port drawn at each start
  would lose them.
- **Packages**: an AppImage for `x86_64` Linux and a per-user NSIS installer for Windows, built
  in containers and in CI, attached to the release like the archives. The code lives in a new
  `desktop/` folder, an npm workspace like `ui/`.
- **First version: unsigned, and no automatic update.** The window may say that a newer release
  exists; it downloads nothing. Signing and updating are the owner's to decide later.

## Consequences

- A new dependency of weight: Electron (MIT; it carries Chromium, BSD-3-Clause, and the licences
  of what Chromium includes, shipped as a file in every package) and electron-builder (MIT) to
  make the AppImage and the installer. Electron follows Chromium's releases: it has to be updated
  regularly, which Dependabot proposes.
- The package grows from about 7 MB (the archive) to about 130 MB: above the "about 100 MB" ADR
  0037 had in mind, far below the 2 GiB a release file may hold.
- The window is tested like the application: Playwright starts the packaged application in clean
  containers of several distributions, runs part of the existing browser tests in it, and checks
  that closing it leaves no process.
- Three points the spike left open are checked when the AppImage is built, not assumed:
  Chromium's sandbox on Ubuntu 24.04, where AppArmor restricts the user namespaces it needs; the
  AppImage on a system without `libfuse2`; the save dialog under Wayland.
- On a machine with no GPU the window passes `--ignore-gpu-blocklist`, or the viewer would show
  its fallback message where a browser on the same machine might not.
- macOS stays out: nothing here prevents an Electron build for it later.

## Alternatives considered

- **Tauri 2.** It drew the viewer correctly, uses as much memory, and makes a smaller AppImage.
  Against it: two engines to keep working (WebKitGTK on Linux, WebView2 on Windows), neither of
  them the one the browser tests run on; WebKitGTK bundled in an AppImage, with the system's
  graphics libraries under it, is the part most likely to differ from one distribution to the
  next, and the spike did not start it; a second test tool (WebDriver), which hung once; a
  viewer held at 60 frames per second on a faster screen, as measured. Its other
  advantage, embedding the control plane in the shell's own process, is one this record declines
  on purpose.
- **Embed the control plane in the shell** (a Rust shell linking `glaise-server`). One process
  less, but the window and the server would crash together, and the package would no longer run
  the binary that the archive and the images run.
- **No window: a launcher that opens the system's browser.** It is what ADR 0037 planned first,
  and it stays available: the archive does exactly that. It is not what the owner asked for: a
  tab among others, no icon of its own, and nothing that stops the application when it is closed.
- **A system web view on Linux only through a `.deb` that depends on WebKitGTK**, instead of
  bundling it. One distribution family per package, which ADR 0037 puts after the AppImage.
