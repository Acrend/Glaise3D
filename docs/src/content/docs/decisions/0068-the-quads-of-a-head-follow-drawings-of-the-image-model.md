---
title: "ADR 0068: The quads of a head follow drawings of the image model"
description: An opt-in, experimental study makes an editable all-quad mesh of the head of a character, beside the model, which it never changes; FLUX.2 klein draws a sparse cage of quads and the contours of the features over grey renders of the head, the shape worker reads the drawings back onto the surface, closes rings of quads round the eyes, nostrils, mouth and ears, fits the mesh to the model and refuses any mesh that fails its geometry checks.
sidebar:
  label: "0068 Quads from drawings"
---

**Status:** Proposed · **Date:** 2026-12-14

## Context

A 3D model of Glaise is a dense mesh of triangles (about a million before the export reduces it).
An artist who wants to animate a face edits a mesh of quads whose edges run round the eyes and
the mouth, in closed loops, so that the eyelids and the lips can bend. The prototype tried a
quad retopology with Blender and it was left out of 1.0 ([parity](../guide/parity.md)).

A local lab (`data/retopo-lab/`, never committed) measured the ways to get there on the models
of the library, from 11 to 14 December 2026:

- **Geometric remeshers** (QuadriFlow, Instant Meshes, AutoRemesher, QuadWild and others,
  compared in the proposal of pull request 202) give clean quads of even size, but no loop
  follows a feature: on the bearded head of the reference, the best tour of quads had 20,494
  quads and **0** closed loops round the eyes, the nostrils, the mouth or the ears.
- **Direction fields** steered by the features were tried and rejected: the loops they promise
  close only where the field is clean, which a face of a generated model rarely is.
- **A retopology driven by the rig's skeleton** was refused by the owner.
- **Drawings of the image model.** Asked to draw a sparse retopology cage over a grey render of
  the head, FLUX.2 klein 4B draws thin dark lines that follow the forms. Read back onto the
  surface through the depth of the render, the cells of nine such drawings make a mesh of quads;
  a second kind of drawing, contours only, outlines the eyes, the nostrils and the ears on the
  front and the two profiles. Rings of quads fitted inside a window round each feature, kept
  whole while the triangles are paired into quads, give the loops.

On the reference head, with its seven windows placed by hand, the result had **9,848 quads and
20 closed loops** (three per eye, two per nostril, two round the mouth, four per ear), one neck
rim, no folded quad and no crossing triangles; a second fit to the model brought the 95th
percentile of the distance to the dense surface from 0.808 to 0.584 thousandths of the model's
height. Mirroring one half, removing rows of quads and drawing more close-ups were tried too and
left out: they pinched the moustache, saved 212 quads, or added density without closing loops.

The lab then placed the windows from the model alone: the head cut of the shape worker gives the
neck, the YuNet face detector of [ADR 0062](0062-the-eyelids-of-a-redrawn-head-are-smoothed-before-it-is-laid.md)
finds the eyes, the nose and the corners of the mouth on a textured front picture, the ears are
placed from the eyes, and each window moves to the darkest contour near it, with a confidence.
Four subjects, fresh drawings, seed 0, no code changed between them:

| Subject | Quads | Loops kept | Audit | Time |
| --- | ---: | --- | --- | ---: |
| The bearded man of the reference | 12,752 | 18 (mouth window refused, confidence 0.37) | valid, P95 0.455 | 2 min 14 s |
| A warrior woman | 10,304 | 8 (eyes, mouth; nostrils and ears refused) | **refused**: 5 crossing triangle pairs | 2 min 20 s |
| A knight, a boy with a collar | 10,272 | 5 (one eye, mouth) | valid, P95 0.648 | 2 min 13 s |
| A witch | | | **refused**: no face found (the head cut is the hat) | |

About two minutes of each run are three loads of the image model, one per prompt; the CPU part is
20 seconds.

## Decision

- **An opt-in, experimental study of the head**, made beside the model, which it never changes.
  It ends at the neck: an open rim, no texture, no reattachment to the body.
- **Three jobs**, chained like the redrawn head of [ADR 0055](0055-the-picture-is-laid-onto-the-head-only-after-the-head-is-drawn-again.md):
  - `shape.topology_prepare` (`model`): cuts the head, raises the neck to under the chin when the
    face says the cut fell under long hair, derives the cameras and the lengths from the head's
    height, and writes the depth buffers, nine grey renders, the textured front picture and the
    common disk the head is flattened onto;
  - `image.topology` (`topology`, `seed` 0 by default, the model of the request, FLUX.2 klein 4B
    by default): draws over the renders, the render as the only reference picture, with the
    prompts of the lab word for word: a `cage` for views 6 to 14 and a `contour` for views 6, 9
    and 10 at 768 pixels, a detailed `front` for view 6 at 1024. Every drawing is saved at 1024;
  - `shape.topology_build` (`topology`, `rings` optional): proposes the ring windows from the face
    and the drawings, or takes those it is given, reads the drawings, assembles them on the
    disk, makes quads, fits them twice to the model and audits the result.
- **One bundle between them**, `topology.json` (format `glaise3d.topology/1`), the first
  artefact of the first two jobs: the model, `settings.json`, `topology.npz` (depths and disk),
  the front picture, the drawings asked for, and, after the second job, the drawings made.
- **The results** of the build: the mesh, `head_quads.obj` (`v` and `f` lines, the coordinates
  of the GLB), the report `topology_report.json` (format `glaise3d.topology-report/1`: counts,
  checks, the windows with their confidence and their loops, the loops as vertex indices of the
  OBJ, the 95th percentile of the distance in thousandths of the model's height, the warnings),
  and the contour drawings with the windows drawn on them.
- **A correction costs no GPU.** Running the build again with moved, resized or turned-off
  windows on the same bundle rebuilds the mesh in seconds; the windows of a report are accepted
  back as they are.
- **A mesh that fails the audit is never returned.** It must be one connected, orientable
  manifold, of quads only, with one rim, no folded quad and no crossing triangles.
- **Quads that cross are separated first.** When the fit pushed a few quads through their
  neighbours or folded them, the vertices round them alone are smoothed until none does. A mesh
  without such quads is left as it is.
- **A refusal that other windows could avoid is a result to correct.** When a window leaves the
  model, two overlap or the mesh fails the audit, the build ends without a mesh: its report holds
  the reason (`refusal`) and the windows, which can be moved and sent back. A study that cannot be
  made at all (no head cut, no face on the front, a drawing with no cell) fails its job. Both
  sentences name the stage, and the view when there is one. A feature with no clear contour is
  left out with a warning instead of being invented.
- **The CPU does the geometry.** Both shape jobs run on the CPU lane and declare a model that is
  code, `glaise-topology` (no VRAM, 4 GB of RAM planned), as the head's jobs declare theirs: in
  the worker's environment, the preparation of the reference head (986,000 triangles) peaked at
  1.8 GB in 19 s and the build at 0.8 GB in 8 s.
- **Three libraries** join the shape worker: scikit-image (BSD-3-Clause) reads the strokes and
  meshes the carved head; Shapely 2.1 or newer (BSD-3-Clause, with GEOS under LGPL-2.1 as a
  shared library in its wheel) partitions the gaps between drawings; libigl (MPL-2.0) answers
  the closest points on the model. scikit-image brings imageio, tifffile (BSD) and lazy-loader
  (BSD). Installed, they take about 56 MB. The lab used Open3D for the closest points and the
  checks; it is not added (hundreds of MB): libigl's AABB tree and NumPy checks replace it.
  MPL-2.0 is a copyleft per file: the project imports libigl unchanged, its own code stays
  Apache-2.0, and the licence of libigl travels in its wheel. The wheel also carries modules
  under other licences (`igl.copyleft`, GPL-3.0; `igl.triangle`, whose licence forbids a
  commercial product): the study does not import them and the worker's image removes them.

## What was checked

- **The port is the lab's arithmetic.** With the closest points of Open3D put back in its place,
  the code of the worker wrote the lab's mesh of the bearded man byte for byte (12,752 quads), the
  knight's too, and refused the warrior woman for the same 5 crossing pairs.
- **libigl in place of Open3D** changes the closest points by up to 8 millionths of the model's
  height on a single query, even on the same inputs: the libraries differ, not the port. On the
  man, the mesh keeps every quad and vertex (12,752 and 12,793), no vertex moves by more than 4.5
  hundred-thousandths, and the audit is the same (P95 0.455, 18 loops, valid). On the knight, two
  vertices move by more than one hundred-thousandth (at most 2.3 thousandths), the mesh is still
  valid (P95 0.647 against 0.648). The warrior woman is still refused, for 7 crossing pairs
  instead of 5.
- **The preparation in the worker** gives the lab's settings key for key, and the same depth
  buffers (the largest difference is 2.2 hundred-thousandths of the height, 7.6 ten-thousandths in
  one view of the crown); from those depths and the lab's drawings the build gives 12,750 quads,
  valid, P95 0.454.

- **The whole chain in the application**, on an RTX 5090 (15 December 2026), with fresh drawings
  of FLUX.2 klein 4B, seed 0, and no correction by hand. The worker keeps the image model loaded
  between the prompts, so the drawings take 16 s once it is there (53 s the first time):

  | Subject | Quads | Loops | Checks | Preparation, drawings, build |
  | --- | ---: | ---: | --- | --- |
  | The bearded man | 16,678 | 20, round every feature | valid, P95 0.330 | 27 s, 53 s, 10 s |
  | The warrior woman | 13,596 | 8 (eyes, left nostril) | valid, P95 0.926 | 26 s, 16 s, 38 s |
  | The knight | 13,920 | 7 (right eye, right nostril, mouth) | valid | 23 s, 16 s, 10 s |

  The knight was first refused for a second rim: corners drawn in two views fell on the same
  place of the disk and stayed two vertices, which opened a hole. They are now one vertex, and the
  same drawings give a valid mesh; the man and the warrior woman are unchanged, byte for byte.

  Proposed nostrils can be wrong: on the knight and the warrior woman one ring sat beside the
  nostril. On the warrior woman, moving both and turning the mouth on gave 12 loops, valid, in 19 s
  with no new drawing. Another seed changes the density a lot: the knight drawn again with seed 7
  gave 5,396 quads, valid, 5 loops, P95 1.133.

## Consequences

- **Placement is assisted.** The windows are proposed, not guaranteed: the shares that place and
  size them were measured on one head. A human face is the only family it was validated on, and
  the fox of the library was not tried. A non-human head, or a face hidden by a visor or a hat,
  gives no face, or disabled windows, and says so.
- **Ears rarely pass.** They were kept on the man only: on the warrior woman and the knight their
  contour drawing was too busy to reach the confidence.
- **Hair and collars are meshed like skin**: the study does not know what is hair.
- **The loops close round a place, not round an anatomy.** A ring round an eye does not prove that
  the eyelid will bend well, nor that a nostril is open. No animation test was run.
- **A drawing is not reproducible across image models.** The texts were measured with FLUX.2
  klein 4B at seed 0; another model or seed draws other lines, and other subjects than the four
  above have not been measured.
- **The interface is not part of this record's first step**: the tasks exist in the workers; the
  simulated worker, the chain and the display of the result come in a second pull request.
- The shape worker grows by about 56 MB of libraries.

## Alternatives considered

- **A geometric remesher**, alone or laid back on the raw surface (pull request 202): even quads,
  no loop round a feature.
- **A field of directions from the features**: rejected in the lab.
- **The rig's skeleton** to place the loops: refused by the owner.
- **Open3D** for the closest points and the checks, as in the lab: a large dependency for two
  queries that libigl and NumPy answer.
- **Hand-set windows only**, as in the first trials: they fit one subject.
