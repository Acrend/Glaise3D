---
title: "ADR 0062: The eyelids of a redrawn head are smoothed before it is laid"
description: Before the redrawn head is laid onto the model, the YuNet face detector finds the eyes on its picture and the relief of the eyelids is smoothed around them, nothing in front of the nose and nothing on the seam moving, and the normal map is flattened under the same weights; on by default, with a switch; amends ADR 0055, under which the mesh never changed.
sidebar:
  label: "0062 Smoothed eyelids"
---

**Status:** Proposed · amends
[0055](0055-the-picture-is-laid-onto-the-head-only-after-the-head-is-drawn-again.md) ·
**Date:** 2026-12-10

## Context

The head of a character is drawn again sharp and laid back onto its texture ([ADR
0055](0055-the-picture-is-laid-onto-the-head-only-after-the-head-is-drawn-again.md)). TRELLIS.2
and Pixal3D model the eyelashes and the eyelids as thin ridges of relief around each eye. The
redrawn picture is laid onto that relief, and its painted lashes fall beside the ridges: from
close, and above all from the side, the eye looks damaged. ADR 0055 says that the mesh never
changes, so nothing could be done about it.

A prototype tried it on five heads of the library (an anime character, two witches with a
pointed hat, a knight with a coarse helmet, a knight with a visor):

- the YuNet face detector found the face on all five redrawn pictures, at a score of 0.92 to
  0.95, and with it both eyes and the tip of the nose;
- a weighted Laplacian smoothing of the mesh in an elliptic window around each eye, faded at its
  edges, removed the ridges, and the colours still fell in place;
- the passes it takes depend on the density of the mesh: on a fine mesh 15 passes left soft
  ridges and 60 removed them; on a coarse one 15 passes already moved points by 7 mm;
- on a witch, the brim of the hat passes in front of the eyes, and its points fell in the window:
  the brim was smoothed too. On all five heads, the eyes lie behind the tip of the nose as the
  camera of the head sees them, by 0.008 to 0.022 of the size of the model. A point nearer the
  camera than the tip of the nose is not an eye: it is a brim, a visor, a lock of hair;
- the smoothing takes under a second, and the projection does not change.

## Decision

- **The eyelids are smoothed before the picture is laid**, in `shape.head_project`, so that the
  projection sees the smoothed surface. The mesh changes around the eyes and nowhere else; the
  seam of the neck never moves.
- **YuNet finds the eyes.** OpenCV's `FaceDetectorYN` runs YuNet (`face_detection_yunet_2023mar`,
  MIT, 230 kB) on the redrawn picture, on the CPU. OpenCV is already in the shape worker. The file
  is copied into the image of the worker from `opencv/opencv_zoo` at a pinned commit, checked by
  its SHA-256. YuNet gives five points per face, the two eyes and the tip of the nose among them,
  which is all this needs. A face under a score of 0.6 is no face.
- **The weights.** Each vertex gets a weight from the camera of the head, which is that of the
  picture: 1 inside an ellipse around each eye (0.46 times the distance between the eyes along
  their line, 0.30 across it), fading to 0 at its edge from 60 % of the way. Weight 0 for:
  - a vertex nearer the camera than the tip of the nose (a brim, a visor, a lock of hair);
  - a vertex more than 0.02 (of the size of the model) behind the surface the camera sees there:
    the back of the head;
  - a vertex that a triangle of the body touches: the seam.
  An eye whose own visible point lies in front of the nose is covered by something, and is left
  alone.
- **The smoothing.** On the points that the UV layout split, welded again, each pass moves a point
  half of the way to the mean of its neighbours, times its weight. The passes are
  ⌈(0.3 × the distance between the eyes ÷ the median edge near the eyes)²⌉, between 3 and 200:
  enough to reach across an eyelid whatever the density of the mesh. A moved vertex's normal is
  turned by what the smoothing changed in the normal of its point; every other normal stays as
  the export wrote it.
- **The normal map is flattened under the same weights.** Otherwise its texels keep the ridges in
  the shading of a viewer. Its texels are drawn towards the flat normal by the weight of the
  surface they lie on, and a few texels beyond the edge of their chart.
- **What is reported.** The fact `eyes` of the result: `{"smoothed": true, "eyes": 2,
  "vertices": …, "passes": …, "largest_move": …, "score": …}`, the largest move as a share of
  the height of the model; or `{"smoothed": false, "skipped": …}` with `turned_off`, `no_face`
  (none found, or not on the head), `covered` (something in front of both eyes) or `no_detector`
  (the file of YuNet is not in the worker). Without smoothing, the mesh, the normals and the normal
  map are written as they were.
- **On by default, with a switch.** `shape.head_project` takes `smooth_eyes` (true unless told
  otherwise). The interface shows **Smooth the eyelids** under the strength of the head in the
  step **Head**, on by default and kept with the other options; a chain sends `smooth_eyes: false`
  only when it is off, so that a worker older than the switch still takes the rest.
- **The licence.** The model that the head's tasks declare, `glaise-head`, reads "Apache-2.0, with
  the YuNet face detector under MIT": commercial use allowed.

## Measurements

RTX 5090, the shape worker's image, `shape.head_project` through the API on the five heads of the
prototype, once with `smooth_eyes` false and once true. "In front of the nose" counts the points
that lie in the two windows on the picture but nearer the camera than the tip of the nose: the
guard holds them, and none moved.

| Head | Score | Eyes | Passes | Points moved | Largest move (of the height) | In front of the nose, held |
| --- | --- | --- | --- | --- | --- | --- |
| Anime character, fine mesh | 0.948 | 2 | 50 | 977 | 0.33 % | 0 |
| Witch 1, hat brim over the eyes | 0.924 | 1 | 23 | 75 | 0.14 % | 1,619 |
| Witch 2, hat brim over the eyes | 0.919 | 2 | 34 | 353 | 0.26 % | 1,198 |
| Knight, coarse helmet | 0.950 | 2 | 7 | 185 | 0.56 % | 10 |
| Knight, visor | 0.918 | 2 | 59 | 1,301 | 0.36 % | 333 |

The ridges are gone from the geometry and from the shading of the normal map, the colours fall
where they did, and the brims of the hats are unchanged. On the first witch, the point YuNet gives
for one eye lies on the brim: that eye counted as covered and kept its relief. With the
smoothing the job took 2 to 4 s more than without it (6 to 12 s against 4 to 8 s, the first job
of the worker left out), the flattening of the normal map included.

## Consequences

- The head of a character is not exactly the shape the 3D model made: the eyelids are flatter,
  and a ridge that was a real feature (a thick painted eyeliner modelled in relief, a scar)
  around an eye is smoothed too. The switch turns it off.
- A redrawn picture whose face YuNet misses (a face hidden by a mask, a muzzle that is not human)
  leaves the mesh as it was, and says so.
- An eye that a brim hides in part can be taken for covered, and keep its relief (one eye of a
  witch, above).
- An eye covered by something that is not in front of the nose (a fringe lying on the face) can
  still have that thing smoothed under its window.
- One small file more in the shape worker's image, and a few seconds more per head.

## Alternatives considered

- **Finding the eyes on the mesh** by its curvature: hair, folds of clothes and ornaments have
  ridges too, and the redrawn picture already says where the eyes are.
- **MediaPipe's face landmarks** (Apache-2.0): many more points than needed, and a new dependency,
  where OpenCV is already in the worker.
- **dlib's 68 landmarks**: its usual model is trained on a dataset whose licence excludes
  commercial use.
- **Smoothing the whole face**: it removes the lips, the nostrils and the ears as well.
