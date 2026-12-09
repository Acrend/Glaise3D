---
title: Trying the Windows installer
description: Where a tester finds the installer of the desktop application for Windows, what it is, and the list of things to try and report before any release carries it.
sidebar:
  order: 5
---

The desktop application ([ADR
0058](../decisions/0058-the-desktop-application-is-a-window-around-the-interface.md)) is built for
Windows on every pull request, by the `installer (windows)` job of CI. That job starts the
packaged application once and stops it; it does not run the installer, and nobody has tried
either on a real machine. No release carries the installer until someone has: this page is the
list for that person.

## What it is

- `Glaise3D-Setup-<version>.exe`, for Windows 10 and 11 on `x86_64`. A build from the sources is
  version `0.0.0`.
- **The demo only**: the real control plane and interface, with simulated workers. The pictures
  and 3D models are placeholders; no GPU is used and nothing is downloaded.
- **Not signed.** Windows SmartScreen warns before it runs; Smart App Control, or the policy of a
  company machine, may refuse it altogether.
- It installs for the current user only and asks for no administrator rights. It does not update
  itself.

## Where to find it

On GitHub, open the **Actions** tab, the **CI** workflow, the latest run on `main` that succeeded,
and download the artifact `installer-windows` at the bottom of the page (a GitHub account is
needed; artifacts are kept 14 days). The zip holds the installer and its `.sha256`. To compare:

```powershell
Get-FileHash .\Glaise3D-Setup-0.0.0.exe -Algorithm SHA256
Get-Content .\Glaise3D-Setup-0.0.0.exe.sha256
```

From the sources, on a Windows machine with Rust, Node.js and [Task](https://taskfile.dev):
`task package:windows`, then `task test:windows:window` for what CI tries.

## What to try

Note for each line whether it went as written, and what you saw when it did not.

1. **Install.** Start the installer. Say what Windows shows (SmartScreen, another warning, a
   request for administrator rights, which there should not be) and what you had to click.
2. **Start** Glaise3D from the Start menu. A window opens on the studio, with a `DEMO` mark
   beside the name. Windows should not ask anything about the firewall: the application listens
   on this machine only.
3. **Make something.** Generate, type a prompt, Generate image, then Make 3D model. The model
   appears in the viewer; turn it with the mouse and switch the display modes (textured, colour,
   clay, wireframe).
4. **Bring a picture in**, once with the file chooser and once by dragging a file from the
   Explorer onto the window.
5. **Export** a model and save it. The save dialog of Windows opens; the file is where you said.
6. **Follow a link** to another site, such as the licence of a model in the Models window. It
   opens in your browser, not in the window.
7. **Start Glaise3D a second time** while it runs. No second window: the first one comes forward.
8. **Close the window.** In the Task Manager, no `Glaise3D.exe`, `glaise.exe` or
   `glaise-mock-worker.exe` is left after a few seconds.
9. **Start it again.** What you made is still in the library, and the language and theme you
   chose are kept.
10. **End it by force**: in the Task Manager, end the task `Glaise3D` while the window is open.
    Within about ten seconds no `glaise.exe` nor `glaise-mock-worker.exe` is left.
11. **Uninstall** it from the Windows settings. The application is removed. The library and the
    logs are kept on purpose, in `%LOCALAPPDATA%\Glaise3D-demo`; delete that folder by hand, and
    `%APPDATA%\Glaise3D` with it.

## What to send back

- The version of Windows (`winver`), the graphics card, and whether your user name holds a
  space or an accent.
- The folder `%LOCALAPPDATA%\Glaise3D-demo\logs` (`window.log`, `glaise.log` and one log per
  worker), zipped.
- A screenshot of every warning or error, and of the window with a model in the viewer.

If the window says that Glaise3D could not start, or has stopped, it names the logs folder and
has a button that opens it: `glaise.log` and `window.log` say why.
