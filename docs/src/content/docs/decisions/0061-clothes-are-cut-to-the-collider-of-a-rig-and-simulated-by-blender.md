---
title: "ADR 0061: Clothes are cut to the collider of a rig and simulated by Blender"
description: A garment is drawn from a sentence (FLUX 3 Klein, then TRELLIS.2), but the cloth is always cut from the measures of a low-poly collider of the rigged body and only coloured from that model; the animation worker drapes the garments on a clip with Blender's own cloth solver and writes the clip again with morph targets.
sidebar:
  label: "0061 Clothes on a rig"
---

**Status:** Proposed · **Date:** 2026-12-10

## Context

The owner asked for a **Textile animation** tab, to the right of **Rig & animation**, where any
number of garments can be added per part of the body (upper body, lower body, head, back), each
with its own settings, drawn from a sentence only, then applied to the clips of the rig.

A prototype outside this repository tried several methods on one generated mannequin (December
2026). What it learned:

- **A generated 3D model is never usable as cloth.** A TRELLIS mesh is a closed, thick shell,
  with no hem and no inside; as cloth it explodes, and as a collider it does too.
- **One low-poly collider works; overlapping hulls or capsules do not.** A 12 mm voxel remesh of
  the body, without the arms and the lower legs, reduced to about a thousand triangles, swollen by
  3 mm and skinned like the body with the arm weights removed, gave 0 penetrations. A collider
  made of capsules let a top sink into the chest.
- **Folded edges in that collider lift a hem by 30 cm.** It must be repaired before use.
- **Garments cut from its measures fit.** A skirt, a top and a cape made from the girths of the
  collider, with a few millimetres of ease and the top band under the armpit, start without
  touching the body.
- **Blender's own cloth solver is six times faster than the alternative tried**, at the same
  quality: about 0.2 s a frame on a CPU.
- **Pins on the collar bones made the cloth explode.** Garments follow the trunk, or the head.
- **A clip that starts on its first pose leaves the cloth frozen.** It must settle first.
  During settling, choose the sign of each bone's identity quaternion to match the scalar
  component of its first rotation. Otherwise the leg can swing through the garment on the
  long arc to an equivalent pose, trapping the cloth before playback begins.
- Moving clips use 24 solver steps per frame for skirts, dresses and coats that reach below
  the knee. At 12 steps a swinging shin could cross the cloth between contact checks. Fitting,
  wind previews and shorter cuts keep the usual 12 steps.

## Decision

1. **Two tasks of the animation worker, on the CPU lane, without a model:** `cloth.garment` and
   `cloth.simulate`. They run Blender as a Python module in the environment the worker already
   has for UniMate, as a child process for the time of a job.
2. **`cloth.garment` cuts one garment to a rig at rest.** It builds the collider of the body as
   above, takes its measures, cuts a pattern for the part of the body (a skirt, a band with
   straps, a cape from the base of the neck, a hood), and colours it from a 3D model of the
   garment, projected texel by texel. It writes the garment as a `.blend`, a preview of the
   dressed body and the texture. Its settings are length, fullness, pleats, straps, ease, layer,
   roughness, sheen, stiffness and weight. The repaired collider is written into the same
   `.blend`: the simulation uses it again rather than repairing another export of the body, which
   Blender 4.0 (the version of the tool's environment) did not always manage.
3. **The look comes from the image and shape workers.** The interface sends one chain: a picture
   drawn by FLUX 3 Klein from a wrapped sentence (the garment alone, front view, on white), its
   3D model by TRELLIS.2 at 512, then `cloth.garment`. Both models are the INT8 variants that fit
   8 GB ([ADR 0035](0035-int8-convrot-weights-without-comfyui.md)). Cutting a garment again with
   other settings starts from the same 3D model.
4. **`cloth.simulate` drapes garments on one clip.** It realigns each garment to the body of the
   clip, skins it to the trunk (or the head), lets the cloth settle from the rest pose to the first
   pose, simulates every frame, and writes the clip again with each garment as morph targets (at
   most 150, spread over the clip).
5. **While simulating, the arms join the collider, down to the fingertips.** They are made the
   same way at 8 mm, their faces turned away from the arm bones, and joined to the collider of the
   trunk; the measures of the garments stay on the trunk alone.
   Body garments use the headless surface for both pattern measurements and collisions. The rig
   retains connected pieces of an assembly, so locks can be removed before voxelization even
   where they touch the shoulders. The neck and skin weights split a continuous mesh. Hoods use
   the head and hair for fitting and both regional colliders during simulation. Saved colliders
   carry their region. Older garments keep their cut and rebuild their collider on the clip.
6. **A garment belongs to the creation of its rig.** `CreateJob` gains `attach_to`: a job that
   names no file of another job joins the creation of the job given, as its child. The picture of
   a garment is attached to the rig, so the whole chain stays in the character's creation; the
   other tabs leave these jobs out.

## Consequences

- No new dependency: Blender is the one the animation tool's environment already locks.
- A garment takes about 30 s to cut; a simulation about 0.4 s a frame for four garments with the
  arms.
- Morph targets make the clip heavy (about 40 MB for four garments over 48 frames). Baking the
  cloth into bones, or keeping fewer targets, would make it lighter; not done.
- The original four patterns have no sleeves: earlier tests caught fabric between the arm and chest.
  The band of a top stays under the armpit.
- The garments are cut for a standing character with two legs, a spine, two arms and a head. Any
  other rig is refused with a message.

## Modular patterns

An optional versioned pattern on `cloth.garment` describes the cut independently of the library
slot. Missing patterns retain the original four cuts. Version 1 combines fitted bodices and
trousers cut across a voxelized rest surface, skirt panels, a hood, or user-drawn panels.
Coordinates on a custom panel wrap horizontally around the rig and increase from foot to crown.
Edges identify a panel and its starting vertex. The worker validates the description before
starting Blender. A plain preview uses the same cutter and requires no generated look.
The fitted part of a cut takes its skin weights from the body surface it was grown from, before
the ease pushes it out, and a point loses the weights of the limb on the other side of the body.
Weighted from its eased position instead, the inside of a trouser leg followed both legs and tore
apart in a walk. The garment file keeps these weights for the simulation.
Before the first frame, a garment of a higher layer is laid over every garment of a lower layer:
where a point of it is not further from the skin than the inner garment over the same patch of
skin, it moves straight away from the skin, by 3 cm at most. Distances to the body are compared,
not the normals of the garments, because open cloth faces either way. Only the original fitting
of a top over a skirt adds a spring that holds the hem while the cloth settles: on the free skirt
of a coat, such a spring dragged the cloth along with the legs.

## Library and rest-pose fitting

The worker fits flexible cuts under gravity against the resting colliders. Straps and fitted
tops hang from the shoulders, skirts and trousers hang from the waistband, capes hang from
the neckline, and hoods rest on the crown. Dresses and coats combine the shoulder and waist
supports. The rest pass leaves fitted cuffs free. Explicit custom pins and rigid panels
retain their mounts. An unpinned connected panel assembly hangs from its upper edge.
A rigid hat seats on the head as a whole. The worker exports the drape and saves the
unloaded cut as the cloth solver's rest shape for the clip. Strappy tops retain their
shoulder skin weights and continuous upper-body collider in clips.

The library retains four primary categories. A cut has one primary category and may cover
additional regions. The editor and the animation worker validate both the category and the
regions allowed for any added panel. A head cut can be a hood or a rigid hat.

The browser measures the rig in its rest pose and constructs an interactive approximation of
a draft from the same cut parameters sent to the worker. Blender's fitted surfaces, seams and
cloth physics are used for the finished result. Changing a draft or trying on completed
pieces never queues a worker job.

The fitted GLB already includes both the body and the garment. Its garment mesh is exported
under the name `Garment_<slot>`. The viewer extracts the mesh in the rig's original coordinate
space so it can display several finished cuts on one body. It orders overlapping pieces by
their configured layers and adds a small fitting clearance. The same renderer captures a
framed view of each finished cut on the rig. IndexedDB caches the screenshot by cut ID.
Named outfits and the current selection are stored by rig ID in browser storage, using the
garments' original job IDs so a successful recut updates the selection automatically.
