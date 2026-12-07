---
title: "ADR 0038: An export drops the walls nobody sees, and closes its openings on request"
description: The triangles no camera around a model can see are removed from every export by default; loose pieces are removed below a share of the surface; a rig or a print asks for the openings to be filled.
sidebar:
  label: "0038 Hidden walls"
---

**Status:** Accepted · amends [0021](0021-rig-and-animation-workers.md) · **Date:** 2026-12-06

## Context

An export rebuilds the raw surface of TRELLIS.2 as a shell around it: an outer skin, and an
inner skin a voxel or two behind. The inner skin is never seen. Clothes worn over a body hide
surfaces in the same way. The prototype removed all of that before reducing the mesh
("suppression des parois cachées", on by default), removed loose pieces below a share of the
surface, and could fill the openings left, for a rig. The rewrite brought none of the three:
[ADR 0017](0017-shape-worker-of-free-software.md) noted that they need a camera and a depth
test, which the worker's rasteriser did not have then. It has had both since the review boards
and the projection of the source picture.

Measured on 6 December 2026 on four exports of a real library, with 160 cameras around each
model: **43 to 52 % of the surface of an export was never seen**. Half of the triangles of a
file, and half of its texture, went to walls nobody looks at. A model asked for with 60,000
triangles showed about 30,000.

[ADR 0021](0021-rig-and-animation-workers.md) (decision 7) gave the rig no export preset
"because every export is one closed skin". That closed skin was the shell, inner side
included.

## Decision

1. **Every export drops the triangles no camera can see**, unless the request turns
   `remove_hidden_walls` off. The search is the prototype's, with its measured settings
   (`workers/shape/src/glaise_shape/hidden.py`): 160 directions spread on a sphere, a picture
   without perspective from each, a triangle kept when it is the nearest one at the centre of
   a pixel, and the kept set widened by two rings of neighbours so that narrow hollows are not
   torn open. It runs on the intermediate mesh, before the reduction to the requested count,
   so the triangles it frees go to the visible surface. The pictures and the rings grow with
   the mesh above 1.5 million triangles. It uses the worker's own rasteriser: no new
   dependency.
2. **Loose pieces below a share of the surface are removed**: `loose_pieces`, 0.1 % by
   default as in the prototype, from 0 (only dust goes) to 2 %. The share is counted after the
   hidden walls are gone. The largest piece always stays: a model of many small parts of equal
   size is not emptied.
3. **`close_openings` fills every opening that is left**, whatever its size: the limit of
   perimeter of CuMesh, 4 cube sides in the prototype, is lifted. The triangles that fill an
   opening are wound like the surface around them. It is off by default: what is seen of the
   model does not need it. A rig does (skin weights leak through an opening) and so does a
   print.
4. **A model made for a rig is closed.** The interface sets `close_openings` in its Rig preset
   and in the requests that chain a 3D model and its rig. This replaces the sentence of ADR
   0021 quoted above; there is still no export preset of the worker for the rig.
5. **A file says what it is.** The result reports `hidden_face_count`, `open_edge_count`
   (counted on the triangles written, 0 for a closed skin) and `closing_face_count`, and the
   three settings; the identity card says whether a requested closing left an edge open. The
   material of a file with open edges, or with neighbours wound against each other, is marked
   double-sided, so that a viewer that draws one side only does not show a hole where the back
   of the skin is seen.

## Consequences

- For the same number of triangles and the same texture, the visible surface gets about twice
  as much of both. The measures taken with this change are on the
  [hardware](../guide/hardware.md) page.
- An export is no longer a closed volume by default. What needs one asks for it. A caller of
  `shape.generate` or `shape.export` that relied on the closed shell sets `close_openings`, or
  `remove_hidden_walls: false` for the surface as it was, inner skin included. The interface
  points a model with openings to the Rig preset before it is rigged.
- Models exported before this change keep their inner skin; exporting them again removes it.
- The search costs 3.5 to 5 seconds on the reference machine for an export of up to 500,000
  triangles, and no new memory peak.
- A triangle smaller than a pixel that no camera samples is dropped although it could be
  seen, unless a neighbour was seen. The rings are what covers this; the prototype judged the
  result on its bench and so are these settings kept as they were.
- Watertight reconstruction for printing (the prototype's Poisson option) is not brought back
  here: it needs Open3D, a new dependency of several hundred megabytes, and damaged fine
  features in the prototype's own tests.

## Alternatives considered

- **Leave the inner skin and double the budgets.** Twice the file for the same picture, and
  the texture still half wasted.
- **Remove the inner skin by its orientation or as a separate piece.** It would miss what is
  hidden for another reason (a body under clothes), and the two skins are joined wherever the
  raw surface is an open sheet.
- **Always close the openings.** It adds triangles where nobody looks and changed nothing
  visible in the prototype's comparisons; it stays a choice.
