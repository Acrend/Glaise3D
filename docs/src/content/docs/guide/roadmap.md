---
title: Roadmap
description: Where Glaise3D stands after 1.2.0, what is merged for the next release, and what comes next.
sidebar:
  order: 2
---

The rewrite proceeds in thin vertical slices: each change leaves `main` in a state that can be run,
tested in CI and released. The version of a release is chosen by the owner when they tag it
([releases](../contributing/releases.md)).

## Where it stands

Glaise3D reached parity with the prototype at **1.0.0**: one request chains a picture, its textured
3D model, its rig and its clips, on the user's own NVIDIA GPU. The [parity page](parity.md) follows
the prototype's checklist line by line. Each release since has been a checkpoint:

| Release | Date | What it brought |
| --- | --- | --- |
| **1.0.0** | 2026-12-06 | The whole chain from one request, carried by the control plane even when the page is closed; characters split into pieces and merged into one model; quality review by local vision models; a choice of models per role ([ADR 0029](../decisions/0029-a-task-runs-with-one-of-several-models.md)); the memory budget read from the machine and models managed from the interface; import of a prototype library; prebuilt images, upgrade in place and remote access with one token |
| **1.0.1** | 2026-12-07 | Hardening: workers answer only the control plane ([ADR 0043](../decisions/0043-a-worker-answers-only-the-control-plane.md)) and the interface is served with a content security policy ([ADR 0044](../decisions/0044-the-interface-is-served-with-a-content-security-policy.md)); lighter exports without the walls nobody sees ([ADR 0038](../decisions/0038-an-export-drops-the-walls-nobody-sees.md)) that give the same file twice ([ADR 0046](../decisions/0046-an-export-gives-the-same-file-twice.md)); a sharper judge; about fifty fixes |
| **1.1.0** | 2026-12-09 | A model painted again from every side by UltraTex or MV-Adapter ([ADR 0049](../decisions/0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md), [ADR 0054](../decisions/0054-mv-adapter-repaints-a-model-beside-ultratex.md)); the head of a character drawn again; post-processing steps run in the order chosen ([ADR 0060](../decisions/0060-the-textures-of-a-model-are-post-processed-by-steps-run-in-the-order-chosen.md)); nvdiffrast downloaded like a model ([ADR 0057](../decisions/0057-nvdiffrast-is-downloaded-like-a-model.md)); the demo in a desktop window on Linux ([ADR 0058](../decisions/0058-the-desktop-application-is-a-window-around-the-interface.md)); seven more interface languages; the 8 GB card workflow run on a real card |
| **1.2.0** | 2026-12-10 | The real workers without Docker on Linux: each worker's engine installed from the Models window, `glaise serve --launch local`, and the desktop application starting them when it finds an NVIDIA driver ([ADR 0063](../decisions/0063-an-engine-is-a-folder-installed-by-uv-from-the-locks-of-the-package.md)); a larger painting size for a repaint; smoothed eyelids on a redrawn head; lighter versions of FLUX.2 klein 4B and FLUX 3 Klein |

The notes of each release, with what changes on upgrade, are on the [releases
page](https://github.com/Acrend/Glaise3D/releases).

## Merged for the next release

- **Clothes.** A Textile stage cuts garments from a library of patterns to the collider of a rig,
  fits them in layers and simulates them on a clip with Blender, or with NeDO for a quick test
  ([ADR 0066](../decisions/0066-clothes-are-cut-to-the-collider-of-a-rig-and-simulated-by-blender.md),
  [ADR 0067](../decisions/0067-nedo-cloth-simulation.md)). A simulation may still leave some
  contact between cloth and body.
- **A quad mesh of the head**, opt-in and experimental: its edges follow drawings of the image
  model, with closed loops round the eyes, the nostrils, the mouth and the ears, made beside the
  model and audited before it is given ([ADR
  0068](../decisions/0068-the-quads-of-a-head-follow-drawings-of-the-image-model.md)). Its rings are
  placed on the drawing and can be moved by hand in the interface. It was validated on human faces
  only.

## Next

- **The real workers on a real desktop.** The desktop application in real mode has run in tests
  only, and the interface does not yet check the host libraries the judge's llama-server needs
  (libgomp, libssl).
- **Smaller cards.** Only the image and 3D models are measured under a reduced budget, and one real
  8 GB card has run the 8 GB workflow; the judge, the rig and the animation were not run under a
  budget ([hardware](hardware.md)). The 8 GB workflow should reach the speed of the same models in
  ComfyUI.
- **The judge.** Reviews of pictures are usable; reviews of 3D models still mark too high.
- **Exports.** Two exports of one model give the same file only while the worker has not
  restarted: part of the 3D pipeline tunes itself once per process.
- **Quad retopology of the whole model.** Not done: the head study above is the lead.
- **Windows and macOS.** Linux comes first ([ADR
  0037](../decisions/0037-linux-packages-come-first-and-stay-small.md)). On Windows the real
  workers would run in a WSL 2 distribution of their own ([ADR
  0059](../decisions/0059-on-windows-the-real-workers-run-in-a-wsl-2-distribution-of-their-own.md),
  proposed); on a Mac, the studio would first be the client of a GPU machine. The [native
  packages](../architecture/native-packages.md) page holds the plan.

Candidates looked at and not started:

- **Denser meshes without a UV layout.** Above four million triangles the UV layout is what
  takes the time (seven minutes of an eight-minute export). A mesh that dense can carry its
  colours on its vertices, with no layout at all: a way to export the raw surface (10 to 24
  million triangles) for printing or sculpting.
- **A refinement of the geometry** with [Direct3D-V3](https://github.com/DreamTechAI/Direct3D-V3)
  (MIT code), which takes a coarse mesh such as ours and answers a mesh of two to five million
  triangles, without textures. Measured on an RTX 5090 at 1536, on two subjects: 65 and 130
  seconds, 13 and 15 GB of VRAM. Its surface is smoother and a face comes out crisper, but small
  relief such as rivets or fur is smoothed away: it is left out for now ([ADR
  0045](../decisions/0045-ultratex-may-repaint-a-model-and-direct3d-v3-waits.md)).
- **WebP textures**, the last advanced option of the prototype that is not back.

## The road to 1.0.0

The milestones below were built in this order on one branch, and none was released under its own
number: they reached users together in 1.0.0.

| Version | Outcome | Done when |
| --- | --- | --- |
| **0.0.1** | Foundations: documentation site, decision records, origins report, CI/CD, releases cut by a tag | The site is live and a tag pushed by the owner publishes a release |
| **0.1.0** | Walking skeleton: control plane, mock workers and the new UI shell | `docker compose up` shows the interface in demo mode without a GPU, and browser tests run in CI |
| **0.2.0** | First real path: text to image through the worker SDK; real model downloads | An image is generated on a GPU from the new stack |
| **0.3.0** | Image to 3D with export presets and the viewer; extensions built once for RTX 30, 40 and 50 | A textured GLB is produced and displayed on at least two GPU generations |
| **0.4.0** | Quality review by local vision models; library with search, filters and variants | A batch is generated, graded and browsed |
| **0.5.0** | Rig and animation | A rigged, animated character is exported as GLB and FBX |
| **0.6.0** | Pieces and assembly | A character is split, regenerated by part and reassembled |
| **0.7.0** | Hardware profiles and the memory panel | The same build adapts to the [memory tiers](hardware.md) |
| **0.8.0** | Import of a prototype library; complete English and French interface | An existing library opens in the new application |
| **0.9.x** | Release candidates: prebuilt images, upgrade path, documentation complete | Outside testers install it with one command |
| **1.0.0** | Feature parity with the prototype, both run modes documented and tested | Every item of the parity checklist in the [origins report](../history/origins.md) is covered or explicitly dropped |

## How versions move

Version numbers are chosen by the owner from the pull requests merged since the last release,
following [Semantic Versioning](https://semver.org/): a new capability raises the minor number, a
fix raises the patch number, and a breaking change raises the major number. The details are in
[releases](../contributing/releases.md).
