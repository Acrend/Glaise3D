---
title: Roadmap
description: The milestones from the 0.0.1 foundations to feature parity with the prototype at 1.0.0.
sidebar:
  order: 2
---

> [!NOTE]
> The milestones up to 0.9.x are written. They were built in this order on one branch and none was
> released under its own number: the version of a release is chosen by the owner when they tag it
> ([releases](../contributing/releases.md)).

The rewrite proceeds in thin vertical slices. Each milestone leaves `main` in a state that can be
run, tested in CI and released.

**Where it stands:** every milestone up to 0.9.x is written. The paragraphs below tell how each one
was reached, in the order it was built. Milestones 0.1.0 and 0.2.0 came first, then most of 0.3.0.
The control plane, simulated workers and the first screen of the interface ran end to end, under
browser tests. With `task up:gpu` the first two real workers replaced the simulated ones: text to
image with FLUX.2 klein 4B, and image to textured 3D model with TRELLIS.2, with two export presets.
The interface shows the model in a 3D viewer (orbit controls, and textured, colour, clay and
wireframe display modes). A picture can be brought instead of generated, and a model can be exported
again with another preset. What is still missing from 0.3.0: the 3D worker has run on an RTX 5090
only, and its extensions are compiled when the image is built instead of being downloaded as wheels.

Most of 0.4.0 exists too. A library gathers each picture with the models and exports made from it,
with a text search, filters, a choice of order and deletion. Several pictures of one prompt are
generated in one click, and a third real worker reviews a picture on request: a local vision model
(Qwen3.5 9B, through llama.cpp) marks it criterion by criterion and lists its defects. The mark is
shown with the picture and in the library, which can be read best mark first and where one click
reviews the pictures shown that have no mark yet (twelve at most). A 3D model is reviewed too: every
export comes with a board of six views of the model, with its colours and in clay, shown under the
model and read by the same vision model. A mark never hides anything. Two other vision models were
added since (Gemma 4 12B and Qwen3.8 27B), chosen where a review is asked. Duels between two results
are left out.

0.5.0 is complete. A finished 3D model can be rigged: a fourth real worker runs SkinTokens, draws
one to three rigs, smooths their skin weights when measures say it helps, keeps the best, and
saves it as GLB and FBX. The viewer shows the skeleton. From a rig, a sentence asks for an
animation clip, which the viewer plays: a fifth real worker runs UniMate, draws one to four
movements, puts each back on the ground, smooths it, cuts it to its cycle when a loop is asked
for, and keeps the one with the fewest measured defects, as GLB and FBX. Its model forbids
commercial use, so it is downloaded only when the user agrees, on a screen that asks
([ADR 0021](../decisions/0021-rig-and-animation-workers.md)). The identity card of a result now
says what may be done with it, from the licences of every model of its line. One request now
chains the stages: a picture, then its 3D model, its rig and the five usual clips (idle, walk,
run, jump, attack), carried out by the control plane even when the page is closed
([ADR 0022](../decisions/0022-a-chain-is-steps-carried-by-a-job.md)). The clips of a character
download as one GLB, and a 3D model as OBJ or STL, built in the interface from the files the
workers wrote ([ADR 0023](../decisions/0023-derived-files-are-built-in-the-interface.md)).

The interface was rebuilt on the layout of the prototype during 0.5.0: a 3D viewer that fills the
centre and lives for the whole session, a tab per stage of a creation, thumbnails in the library and
the history, variants and versions beside the model, VRAM and RAM gauges, colour themes (twenty
palettes today, a palette of your own and three skins), and a phone layout.

0.6.0, 0.7.0 and 0.8.0 were written next. For 0.6.0: a picture is edited by an instruction, or
becomes the front view of a character taken from a photograph, with its back and its sides. What is
drawn from a picture is an entry of the library of its own that names its source ([ADR
0025](../decisions/0025-a-creation-drawn-from-another-keeps-a-source.md)). A framing, chosen or read
from the prompt, completes the prompt of a picture. A character is split into pieces, each drawn
alone and given its 3D model; a sixth real worker, on the CPU, places the pieces against the picture
and a one-block model of the whole character and merges them into one model with one texture, and an
editor moves, turns, scales and mirrors a piece in between. A 3D model has a chosen number of
triangles, a normal map that keeps the relief the reduction loses, is turned to face the front, and
gets the source picture projected onto its texture. On an RTX 5090 the whole path ran from a prompt
to an assembled character. What 0.6.0 leaves out: quad retopology. Its known weakness: the pieces
are drawn by FLUX.2 klein 4B, not by the image model the prototype tuned its wording on. The body,
the head with its hair, the bald head, the hair, the legs, the arm, the hand and the foot were tried
on six characters. The hair, the torso and the legs came out right once their request was worded as
an instruction. What stays weak: a shoe may take the colour of the clothes, a bald head loses a
beard, and a body may keep a hat.

For 0.7.0: the memory budget is read from the machine (the card, what is free on it, the RAM), may
be chosen in the interface and is then remembered. A panel opened from the gauges shows what holds
memory and parks or unloads the model of an idle worker. A window lists every model with its
licence, its size on disk, whether its files are there and whether it fits the budget, downloads it
and deletes it ([ADR
0024](../decisions/0024-the-memory-budget-is-detected-and-models-are-managed-from-the-interface.md)).
What it leaves out: the image and shape models have a measured reduced mode
([hardware](hardware.md)); the judge, the rig and the animation were not run under a budget, and no
real card below 32 GB has run any of it.

For 0.8.0: a library of the prototype is imported from the interface. Each picture, 3D model,
rig and clip becomes a finished job with its file copied
([ADR 0026](../decisions/0026-a-prototype-library-is-imported-as-finished-jobs.md)); the 646
items of a real library came through. The library is read page by page, shows a grid or a list,
is walked with the arrow keys and marks what was never opened. Two models of a creation are
compared side by side with linked cameras.

For 0.9.x, the release candidates, the packaging is written. A reusable workflow builds the seven
images (the application and the six workers) and publishes them to the GitHub Container Registry
when the owner pushes a release tag. `compose.yaml` and `compose.gpu.yaml` now pull those images and
the builds from the sources moved to two overlays, `compose.build.yaml` and
`compose.gpu.build.yaml`, which the Taskfile uses so that the developer workflow does not change.
[Upgrading](upgrading.md) is setting a newer version: the library is copied, then brought forward in
place, and a library written by a newer version is refused untouched ([ADR
0028](../decisions/0028-a-library-is-upgraded-in-place-after-a-copy.md)). The application opens to
another machine with one token, asked by the control plane itself, which refuses to start reachable
without one ([ADR 0027](../decisions/0027-one-token-opens-the-application-to-another-machine.md)). A
user guide covers installing, the studio, remote access and troubleshooting, in English and French.
A 3D model takes up to four million triangles instead of 500,000, and the fine settings of the
prototype are back under Advanced: texture size, smoothing, sharpness, a crisp metal map, the steps
and the guidance of the geometry. The mark of the application takes the colours of the palette.
Installing from the released images is new and little tested.

Since then, a task runs with one of several models, chosen per request ([ADR
0029](../decisions/0029-a-task-runs-with-one-of-several-models.md)): FLUX 3 Klein and Qwen-Image
2.1 Turbo beside FLUX.2 klein 4B, with lighter versions of the image models; Pixal3D beside
TRELLIS.2, and RMBG-2.0 beside BiRefNet for the cut-out ([ADR
0030](../decisions/0030-shape-cutout-choice.md)); UniRig beside SkinTokens ([ADR
0031](../decisions/0031-unirig-in-the-rig-worker.md)). The Models window offers workflows that
set these choices for a size of card, and takes the Hugging Face token that some models ask for
([ADR 0032](../decisions/0032-a-hugging-face-token-entered-in-the-interface.md)).

The cleaning of an export is back as well ([ADR
0038](../decisions/0038-an-export-drops-the-walls-nobody-sees.md)): the walls no camera sees,
which were half of the triangles and of the texture of every file, are removed, loose pieces go
below a chosen share of the surface, and a model made for a rig has its openings closed. A 3D
worker built from the sources may also have nvdiffrast, chosen per request and counted in the
licence of what it makes ([ADR
0039](../decisions/0039-nvdiffrast-may-be-added-by-who-builds-the-worker.md)).

A round of hardening and fixes followed on 7 December. A worker answers only the control plane: it
listens on the loopback address unless told otherwise and refuses a request sent by a web page
([ADR 0043](../decisions/0043-a-worker-answers-only-the-control-plane.md)), and the interface is
served with a content security policy and headers that forbid framing it ([ADR
0044](../decisions/0044-the-interface-is-served-with-a-content-security-policy.md)). The import of
a prototype library no longer follows symbolic links, and the event stream ends with its session.
Deleting a model removes its files one by one and keeps those another model still reads. A queued
job fails when its worker stays unreachable instead of waiting for ever. The number of pictures of
one prompt is chosen from 1 to 16, and the model of a stage is chosen from its chip in the header.
The same night measured every image and 3D model on an RTX 5090. It found that the default judge
gives 100 to most pictures, and that two exports of one latent were not the same file. Fixes for
both wait for the owner's review.

A finished 3D model can be painted again from every side by
[UltraTex](https://github.com/yiboz2001/UltraTex): six views painted from the source picture, laid
onto the model's own texture, the base colour and, on request, the metalness and roughness. It runs
in the 3D worker, from files that need no account (12.1 GB instead of 35.5 GB as prototyped), in
about 30 seconds of painting on an RTX 5090. Its model forbids commercial use, so it is downloaded
only from the Models window, once the user accepts its licence ([ADR
0049](../decisions/0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md), which brings it
forward from after 1.0). [MV-Adapter](https://github.com/huanngzh/MV-Adapter) on SDXL is the other
choice: the colours only, in about 22 seconds of painting, and its results may be used commercially
([ADR 0054](../decisions/0054-mv-adapter-repaints-a-model-beside-ultratex.md)).

The projection of the picture, the head of a character drawn again and this repaint are the three
steps of the post-processing of a model: each is turned on or off before the model is made, they
run in the order chosen, each on the result of the one before, and each keeps a version of its own
([ADR
0060](../decisions/0060-the-textures-of-a-model-are-post-processed-by-steps-run-in-the-order-chosen.md)).

nvdiffrast reaches the published images in the same way: its wheel, compiled once for the 3D
worker, is downloaded from the Models window when the user accepts its licence, and the images
stay without it ([ADR 0057](../decisions/0057-nvdiffrast-is-downloaded-like-a-model.md)).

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

The [parity page](parity.md) follows the checklist line by line: what is done, in which version
the rest is planned, and what is proposed to be left out of 1.0.

Installable packages for Linux, Windows and macOS: Linux comes first, before 1.0.0 ([ADR
0037](../decisions/0037-linux-packages-come-first-and-stay-small.md), which supersedes [ADR
0014](../decisions/0014-desktop-packaging-stays-open.md)). Each release already carries the demo as
a Linux archive that runs without Docker, and the same demo can be built as a desktop application,
a window of its own in one AppImage ([ADR
0058](../decisions/0058-the-desktop-application-is-a-window-around-the-interface.md)). The [native packages](../architecture/native-packages.md)
page plans the rest: one small package (an AppImage first) whose engines, PyTorch and the CUDA
libraries, are installed from the interface like the models, and the tracks open for Windows (WSL 2
first) and macOS (a client of a GPU machine first, then what Metal can run).

Candidates looked at and not started:

- **Denser meshes without a UV layout.** Above four million triangles the UV layout is what
  takes the time (seven minutes of an eight-minute export). A mesh that dense can carry its
  colours on its vertices, with no layout at all: a way to export the raw surface (10 to 24
  million triangles) for printing or sculpting.
- **A refinement of the geometry** with [Direct3D-V3](https://github.com/DreamTechAI/Direct3D-V3)
  (MIT code), which takes a coarse mesh such as ours and answers a mesh of two to five million
  triangles, without textures. It would take the place of the relief refinement the prototype
  tried. Measured on an RTX 5090 at 1536, on two subjects: 65 and 130 seconds, 13 and 15 GB of
  VRAM. Its surface is smoother and a face comes out crisper, but small relief such as rivets or
  fur is smoothed away: it is left out for now
  ([ADR 0045](../decisions/0045-ultratex-may-repaint-a-model-and-direct3d-v3-waits.md)).
- **WebP textures**, the last advanced option of the prototype that is not back.
- **Quad retopology and levels of detail.** Measured on 24 generated models: quads from
  AutoRemesher (MIT) laid back on the raw surface come closer to the raw model than today's
  triangles at the same budget, in 15 to 70 seconds of CPU. LCQRemesh, whose GPL parts would be a
  downloaded engine, gives the best edge flow. No learned retopology was good enough. Levels of
  detail would be a meshoptimizer chain (50, 25 and 10 %) written as separate files or `MSFT_lod`
  levels. Not planned for 1.0 ([ADR
  0066](../decisions/0066-quad-retopology-is-a-geometric-remesh-laid-on-the-raw-surface.md)).

## How versions move

Version numbers are chosen by the owner from the pull requests merged since the last release, following
[Semantic Versioning](https://semver.org/). Before 1.0.0, a new capability raises the minor number
and a fix raises the patch number. The details are in [releases](../contributing/releases.md).
