---
title: "ADR 0066: Quad retopology is a geometric remesh laid back on the raw surface"
description: Measured on 24 generated models at five budgets, no learned retopology beats the geometric ones; quads come from AutoRemesher (MIT) laid back on the raw surface, LCQRemesh with its GPL parts is a downloaded engine for a better edge flow, and levels of detail are a meshoptimizer chain.
sidebar:
  label: "0066 Quad retopology"
---

**Status:** Proposed · measured on an RTX 5090 and its CPU only · **Date:** 2026-12-11

## Context

An export today reduces the clean skin of a model to a number of triangles with
fast-simplification, behind a silhouette check (`workers/shape/src/glaise_shape/decimate.py`). The
result is right for a game engine, but nobody can edit it: there are no edge loops, its density
follows curvature only, and a 3D artist starts by remeshing it. 0.6.0 left quad retopology out
([roadmap](../guide/roadmap.md)). The prototype remeshed with QuadriFlow on a closed volume, then
shrink-wrapped the result, and magnified the head and the hands so they got more faces; QuadWild
with Bi-MDF was tried there and gave nothing conclusive ([origins](../history/origins.md)).

On 2026-12-11 the owner asked what retopology Glaise should offer: real edge flow, a density that
follows the shape and, if possible, the meaning of the parts, the details, silhouette and creases
kept, a chosen face count, a mesh a rig can use. The request also asked for the learned methods of
2025 and 2026 to be checked, every licence (code, weights, dependencies) to be read, non-commercial
models to be kept apart, and no model to be adopted whose results do not convince.

### What was measured

A lab outside the repository (`data/retopo-lab/`, Docker images and a Taskfile) ran every candidate
it could build on the same inputs and measured the results the same way.

- **Corpus:** 24 models. 21 come from Glaise itself (FLUX.2 klein, then TRELLIS.2 or Pixal3D, about
  one million triangles each): 6 characters, 4 garments, 4 organic models (a dragon, a wolf, a
  head, a tree), 7 mechanical objects. 3 more are CAD parts (a gear, a bracket, a flange) with
  exact creases. One generated robot is broken on purpose: it tests robustness.
- **Input:** each method reads the same 200,000-triangle closed shell rebuilt from the raw model,
  as an export reads the clean skin. Its own distance to the raw model (1.6 ‰ of the diagonal,
  median) is a floor under every method that does not go back to the raw surface.
- **Budgets:** 2,000, 5,000, 10,000, 25,000 and 50,000 faces.
- **Measures:** distance to the raw model both ways (Chamfer, 95th percentile, Hausdorff) as a
  share of the diagonal, surface lost, silhouettes from 14 cameras, creases kept; share of quads,
  irregular vertices (poles), shape of the quads, closed edge loops and their length, holes, pieces,
  error against the budget; time, RAM and VRAM; density in the head and hands (zones found on the
  skeleton of the rig worker); and a pose test.
- **Pose test:** the skeleton and skin weights that the rig worker (SkinTokens) gave the raw model
  are carried over to each result. Elbows bend 70°, knees 60° and the neck 30°. Measured around the
  bent joints on four characters: the distance to the bent raw model, folded faces and squashed
  faces.

### Results

Medians over the 24 models at 10,000 faces asked. Distances are in ‰ of the diagonal. Times are
CPU seconds from runs made several at a time, so they are only orders of magnitude.

| Method | Faces | Quads | Poles /1k | Edges in loops | Chamfer | Silhouette | Success | Time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AutoRemesher, laid on the raw surface | 13,318 | 99 % | 36 | 10 % | 0.70 | 0.990 | 24/24 | 15 s |
| QuadriFlow, laid on the raw surface | 9,499 | 100 % | 36 | 3 % | 0.77 | 0.986 | 24/24 | 19 s |
| LCQRemesh (with libQEx), laid on the raw surface | 9,474 | 100 % | 18 | 24 % | 1.07 | 0.981 | 24/24 | 63 s |
| LCQRemesh without its GPL parts, laid | 8,948 | 100 % | 20 | 19 % | 1.06 | 0.967 | 24/24 | 148 s |
| meshoptimizer (triangles) | 10,000 | 0 | 359 | — | 1.53 | 0.980 | 24/24 | 3 s |
| fast-simplification (triangles, today) | 10,000 | 0 | 420 | — | 1.58 | 0.975 | 24/24 | 3 s |
| AutoRemesher | 13,318 | 99 % | 36 | 10 % | 1.57 | 0.981 | 24/24 | 34 s |
| openclare | 9,970 | 100 % | 50 | 14 % | 1.68 | 0.968 | 23/24 | 139 s |
| QuadriFlow | 9,499 | 100 % | 36 | 3 % | 1.71 | 0.977 | 24/24 | 13 s |
| LCQRemesh (with libQEx) | 9,474 | 100 % | 18 | 24 % | 1.92 | 0.977 | 24/24 | 93 s |
| Instant Meshes | 9,462 | 100 % | 59 | 7 % | 2.15 | 0.956 | 23/24 | 7 s |
| QuadWild Bi-MDF | 22,320 | 100 % | 76 | 1 % | 1.54 | 0.985 | 23/24 | 104 s |
| SQuadGen (learned) | 8,960 | 100 % | 51 | 54 % | 3.49 | 0.939 | 18/24 quad meshes | 200 s, 18 GB |
| LATO.2 (learned, triangles) | 9,530 | 0 | 149 | — | 1.98 | 0.960 | 72/72 ran, 1–2/24 closed | 36 s, 7 GB |

What the numbers and the renders say:

1. **Laying the result back on the raw surface is the largest gain.** The lab moves each vertex
   along its normal onto the raw model; QuadriFlow's variant takes the closest point instead. Either
   way the remeshers start from a shell that has already lost detail. Going back to the raw surface
   halves their distance (QuadriFlow 1.71 to 0.77, AutoRemesher 1.57 to 0.70) and puts quads ahead
   of plain decimation. It costs seconds.
2. **AutoRemesher gives the cleanest grid at that fidelity.** QuadriFlow laid on the raw surface is
   as close in numbers but crinkled in the renders (ears, folds): the closest point follows the
   raw model's own noise. AutoRemesher misses the budget:
   +33 % at 10,000 and +43 % at 5,000 with one factor calibrated once. At the same face count the
   two are about as close to the raw model.
3. **LCQRemesh has the best edge flow.** It has the fewest poles and the most edges in closed loops,
   with loops around limbs, ears and the tail. It is not semantic: no loops around the eyes or the
   mouth. With its two GPL parts removed (CHOLMOD and libQEx), 23 of 24 results have holes
   instead of 5, and at 5,000 faces they are further from the raw model (Chamfer 3.70 against
   2.54). The CHOLMOD part is free to replace; libQEx is not. It also falls short of small
   budgets (a median of 4,036 faces for 5,000 asked, 1,148 for 2,000), and is then further from
   the raw model than the others.
4. **QuadWild Bi-MDF cannot hold a small budget on generated models.** Their noisy creases cut
   them into thousands of patches, and each patch needs its own quads: about 9 times the budget
   at 2,000, 2.2 times at 10,000.
5. **At 2,000 faces, triangles stay closer.** meshoptimizer is at 1.92 ‰, the best quads laid on
   the raw surface at 2.18 ‰: too few quads lose thin parts (12 % of the surface). Quads are for
   5,000 faces and more.
6. **No learned method is good enough.**
   - SQuadGen keeps simple CAD parts clean, but on 6 of 24 models it writes no quad mesh at all.
     Its loops on characters are fragmented: a simplicity of 0.06 to 0.18, where its paper reports
     0.48. It reaches its budget only by factors of 4 and stops below 20,000 faces.
   - LATO.2 writes triangles with random winding, 13 to 27 pieces and hundreds of holes. After a
     repair, 10 to 17 of 24 results are closed.
   - Neither was integrated.
7. **The pose test does not separate the good methods.** With the same weights and the same bend,
   every geometric method keeps the bent joints as close as at rest (within 0.1 ‰), and fewer than
   1 % of faces fold. Only SQuadGen (2 %) and LATO.2 (1 %) do worse. Edge loops matter for an
   artist who paints weights or corrective shapes; with Glaise's automatic rig they changed nothing
   measurable.
8. **Denser zones from the skeleton work, but cost.** Magnifying the head and the hands before
   remeshing gives them 1.5 to 2.9 times their share of faces, at the price of more poles and fewer
   loops around them. It stays an option to try.

### Licences of what was measured

| Candidate | Code | What else it brings | Usable as |
| --- | --- | --- | --- |
| AutoRemesher 1.2 (core library) | MIT | Its own solver and quad extraction; Eigen's `SimplicialLDLT` with AMD ordering (LGPL-2.1 code), meshoptimizer (MIT), TBB (Apache-2.0); Qt only in its interface | A separate program, or in the worker with Eigen limited to its MPL-2.0 part |
| QuadriFlow | BSD-3 with a grant-back clause | Eigen LGPL-2.1 parts in the default build; the MPL-2.0-only build fails on some meshes | Same |
| LCQRemesh | Apache-2.0 | libQEx (GPL-3) and CHOLMOD through scikit-sparse (GPL); its learned field, CrossLift, needs FLUX.1-Depth-dev (non-commercial) | An engine downloaded on the user's consent, in its own process |
| openclare | GPL-3.0-or-later | — | Same |
| QuadWild Bi-MDF | GPL-3 | Gurobi and Blossom V off | Same; not chosen |
| meshoptimizer, fast-simplification | MIT | — | In the worker |
| SQuadGen | MIT code and weights | PyMeshLab (GPL-3) for its own remesh; Blossom V (non-commercial), removed for the lab | Not chosen |
| LATO.2 | MIT code and weights | flash-attn, torch-scatter, spconv | Not chosen |
| TriFlow, NeurCross, MeshFlow, BPT, CrossLift | Non-commercial, AGPL, Meta FAIR non-commercial, a licence that excludes the EU, gated non-commercial weights | — | Not run, or kept apart |
| TopGen, QuadGPT, QuadLink, CrossGen | No code published | — | — |

## Options

1. **Keep triangles only.** Leaves the gap of 0.6.0 open.
2. **AutoRemesher laid back on the raw surface, in the shape worker.** It is permissive, fast,
   succeeded on every model, and comes closest to the raw surface. Its edge flow is ordinary.
3. **Option 2, and LCQRemesh with its GPL parts as an engine** downloaded when the user accepts
   its licence, run in its own process, for a better edge flow at a few minutes per model.
4. **A learned retopology** (SQuadGen, LATO.2). Rejected on the measures above.

## Decision

Option 3.

1. **The reduction of an export gains a choice: triangles (today), quads, or quads with a better
   flow.** The quads replace `decimate` in `export.py` and read the same clean skin. They are laid
   back on the raw surface through the BVH the export already builds for the bake. The UV layout,
   the textures and the normal map are made from the result as today. A GLB stores triangles: each
   quad is written as two triangles. A format that keeps polygons (OBJ, and FBX from the rig) keeps
   the quads.
2. **Quads are AutoRemesher's core library, built without its interface.** Either Eigen is limited
   to its MPL-2.0 part (a COLAMD or natural ordering instead of AMD), or it is a separate program in
   the worker image. Its face count is corrected by a second pass, because one fixed factor misses
   by up to 40 %. Its licence is MIT, so it needs no consent.
3. **Quads with a better flow are LCQRemesh with libQEx and CHOLMOD**, installed as an engine
   ([ADR 0063](0063-an-engine-is-a-folder-installed-by-uv-from-the-locks-of-the-package.md)) and
   downloaded from the Models window once the user accepts the GPL. It runs as a separate process
   that reads and writes mesh files, so nothing GPL is linked into Glaise. Its result is laid on the
   raw surface like option 2's. Its field from a picture (CrossLift) is not taken: its depth model
   forbids commercial use.
4. **Denser head and hands** (zones read from the rig's skeleton, magnified before the remesh) stay
   an experiment. They are not offered until a measure shows they help a rig or an artist.
5. **Levels of detail are a meshoptimizer chain** (MIT): the exported mesh reduced to 50 %, 25 % and
   10 % of its faces, written as separate files or as `MSFT_lod` levels of one GLB. It is on the
   roadmap, not for now.
6. **The learned methods are measured again when new code or weights appear**, with the same lab,
   corpus and measures, before any of them is proposed.

## Consequences

- An export with quads takes 15 to 70 seconds more on the CPU at 10,000 to 25,000 faces, and about
  1 GB of RAM. LCQRemesh takes one to five minutes, and up to 24 GB of RAM at 2,000 faces.
- The quads are 99 % quads, not 100 %: a few triangles remain where AutoRemesher closes a
  singularity.
- AutoRemesher leaves holes on 10 of 24 models, and so does QuadriFlow on 16. They are small (a few
  edges each), and the export's step that closes openings must run after the remesh.
- The lab and its corpus are not part of the repository (`data/` is never committed). Turning this
  record into code brings only what the worker needs: the remesher, the projection and a test on a
  small mesh.
- Glaise's automatic rig showed no gain from edge loops. The case for quads is the artist's: a mesh
  they can edit, subdivide and weight by hand.

## Not done

- The non-commercial and AGPL candidates (TriFlow, NeurCross, MeshFlow) were not run, even kept
  apart. No result above depends on them.
- SQuadGen was run with one sample per model, where its paper takes the best of four.
- No artist judged the results, and no rig was painted by hand.
