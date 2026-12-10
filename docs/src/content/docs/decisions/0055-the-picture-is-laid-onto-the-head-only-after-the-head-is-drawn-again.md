---
title: "ADR 0055: The picture is laid onto the head only, after the head is drawn again"
description: An option of a generation cuts the head of a character by script, draws it alone from the picture's camera, has the image worker draw it again sharp, and lays that picture onto the head's texels only; three jobs that pass each other a JSON bundle, with no change to the chain protocol.
sidebar:
  label: "0055 Head-only projection"
---

**Status:** Proposed · amended by
[0060](0060-the-textures-of-a-model-are-post-processed-by-steps-run-in-the-order-chosen.md) and
[0062](0062-the-eyelids-of-a-redrawn-head-are-smoothed-before-it-is-laid.md) ·
**Date:** 2026-12-08

Builds on the projection of the source picture of the export and of a repaint ([ADR
0049](0049-ultratex-repaints-a-model-in-the-shape-worker-for-1-0.md)) and on chained jobs ([ADR
0022](0022-a-chain-is-steps-carried-by-a-job.md)).

## Context

The export projects the cut-out source picture onto the texture where it sees the surface well. On
a full-length character the face covers about a hundred pixels of that picture: projected, it stays
blurred, and the face is what people look at first.

A prototype on an RTX 5060 Laptop (8 GB) tried another way. The head is cut from the model and
drawn alone from the camera of the picture, filling the frame. The image worker draws that drawing
again, sharp, keeping its outline and features in place. The redrawn picture is then laid onto the
head with the known camera. Before and after, on an anime character: a sharp face, no visible
seam, eyes and mouth where they were.

## Decision

- **An option of a generation, "Project the picture onto the head only".** It is offered under
  "Project the picture onto the texture" when a generation is started (from a picture, or chained
  after an image), when the workers offer the three tasks below. The two are never on together:
  turning one on turns the other off, and the generation then runs without its own projection.
- **Three jobs, chained after the generation.**
  - `shape.head_cut` (shape worker): a script cuts the model into head and body, remembers the
    seam, finds the camera of the cut-out source picture kept beside the model, and draws the head
    alone from it at 768 pixels, filling 90 % of the frame. It also cuts the same square from the
    source picture, seen from the same camera (`head_source.png`): the head as the picture drew it,
    lying over the drawing;
  - `image.head` (image worker): the drawing is drawn again with a fixed instruction, at 768 × 768,
    with the image model the person chose, given both pictures: the drawing for the outline and
    the places of the features, the head of the source picture for the face, the colours and the
    detail that the texture of the model lost. With FLUX 3 the drawing does not start from
    noise but from the render itself, noised to a strength the person sets under the option
    (0.985 by default: the last 7 of its 8 steps). Given as a reference only, the source picture
    took over the layout, and the projection no longer followed the shape of the model. The right
    strength depends on the character: on one, 0.96 kept a lock over the eye and sharpened it;
    on another, whose fringe hid the eyes on the model, only 0.985 drew them; at 0.92 the render
    barely changes;
  - `shape.head_project` (shape worker): the redrawn picture, cut out with the drawing's own
    silhouette, is laid with the known camera onto the head's texels only, fading in over 1.2 % of
    the model's height above the seam. The result is a new version of the model, which the rig
    steps then take.
- **The mesh never changes.** Only the head's texels of the base colour do, so the head stays on
  the body exactly where it was: nothing has to be put back together. (Amended by [ADR
  0062](0062-the-eyelids-of-a-redrawn-head-are-smoothed-before-it-is-laid.md): the relief of the
  eyelids is smoothed first; the seam still never moves.)
- **The jobs pass each other a bundle, `head.json`.** A step of a chain receives one file of its
  parent. The bundle names the others: the model, the cut (`head_cut.npz`: the head's triangles
  and the seam), the drawing, the six settings of its camera, the height of the plane, and, once
  redrawn, the picture, and the head cut from the source picture. The redrawn picture has the role
  `head_picture`, not `image`, so that it does not become the picture of the creation. The chain
  protocol does not change.
- **Where to cut, by script.** A horizontal plane is moved down the upper part of the model and
  the length of each section near the axis of the head is measured. Going down from the widest
  section of the head, the neck is the narrowest section before the model widens again (shoulders,
  a high collar, a gorget). Above the plane, only what lies within 1.2 times the head's radius of
  its axis is the head: the top of a pauldron stays with the body. Then a piece that the cut left
  floating on one side, while it was attached before the cut, changes sides: a braid that falls
  below the neck follows the head. Points that the UV layout split are welded first.
- **Memory is planned through a model that is code.** The two shape tasks declare
  `glaise-head` (role `head`, Apache-2.0, nothing to download, 1,024 MiB of VRAM, 6,000 MiB of
  RAM), so that the control plane moves the image model off the card before them, as for any task.

## Measurements

RTX 5060 Laptop, 8 GB, WSL 2, the prototype's script, three characters (anime with a long braid,
princess with a crown, knight with a helmet and pauldrons):

- **The cut** takes 7 s on 491,000 triangles and under 1 s on 57,000; with the camera and the
  drawing, the shape worker peaks at 674 MiB of VRAM.
- **The redrawing** with FLUX 3 Klein INT8: 768 × 768 peaks at 6.8 GB and takes 33 s; 1024 × 1024
  ran out of memory on that card.
- **The projection** covers the face and what the picture sees of the head: 32 % of the head's
  texels on the anime character. The back of the head keeps its colours.
- **The three jobs in the stack**, on the knight (57,000 triangles): the chain ran in about 3
  minutes, most of it the image model loaded and run once; the projection covered 18 % of the
  helmet's texels, with no visible seam at the neck.

## Consequences

- A generation with the option makes three more jobs before the rig steps.
- The redrawing depends on the image model: a model that moves the eyes or redraws the outline
  puts colours beside the features.
- Black outlines that a stylised model draws in spite of the instruction are laid onto the texture.
- Where the model differs from the picture (hair shorter, a braid elsewhere), the image model
  hesitates between the two pictures, and a feature can move a little from where the mesh has it.
- Holes in the mesh stay holes: only the texture changes.

## Not done

- Views from three-quarters left and right, so that the sides of the head are redrawn too.
- Drawing the geometry of the head again, which would need the head and the body to be sewn back.
- The option on an export again or a repaint: only a new generation offers it.
