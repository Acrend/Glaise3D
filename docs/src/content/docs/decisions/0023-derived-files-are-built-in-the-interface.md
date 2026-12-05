---
title: "ADR 0023: Derived files are built in the interface"
description: OBJ, STL and the one GLB that holds every clip of a character are made in the browser from the files a worker already wrote, not by a new task.
sidebar:
  label: "0023 Derived files"
---

**Status:** Accepted · **Date:** 2026-12-05

## Context

Three downloads were missing for parity with the prototype: a 3D model as OBJ, as STL, and one
GLB holding every clip of a character instead of one file per clip.

None of them needs a model, a GPU or Blender. Each is a rearrangement of a GLB that a worker
already wrote:

- STL is the triangles of the model; OBJ is the same with its base colour picture beside it.
- The clips of one rig are GLB files with the same skeleton, bone for bone. Putting them in one
  file means copying the key frames of each clip after the data of the first and aiming them at
  the bones of the same name.

The prototype converted OBJ and STL in its web service, at download time, with a Python mesh
library. The control plane here is written in Rust and reads no mesh
([ADR 0005](0005-rust-control-plane-python-model-plane.md)).

## Decision

1. **The interface builds these files**, when the user asks for the download, from the GLB the
   viewer can already load. Nothing is stored: asking again builds again.
2. **Clips are merged as bytes.** The first clip is kept whole; the others only give their
   animations. Nothing is decoded and encoded again, so the model, its textures and its key
   frames come out exactly as the workers wrote them. A clip made for another skeleton is
   refused.
3. **OBJ comes as a ZIP** with its material file and the base colour picture as the model
   stores it; **STL is turned so that up is +Z**, which is what slicers expect, where glTF has
   +Y up.
4. The code is plain TypeScript with unit tests (`ui/src/lib/export/`): a GLB reader and
   writer, a ZIP writer without compression, and the two exporters of three.js, which is
   already a dependency.

## Consequences

- No new task, no worker to rebuild, no file kept twice on disk. The downloads work in demo
  mode like everywhere else.
- A client of the API that is not the interface does not get these files. If a script needs
  them one day, the same rearrangements can become a task of a worker; the formats will not
  change.
- A model of 500,000 triangles becomes an OBJ of tens of megabytes built in the browser's
  memory. That is within what a desktop browser holds, and it was not measured on a phone.
- The merged GLB only knows the clips. The FBX files stay one per clip.
- Only the base colour picture goes with the OBJ: the format has no agreed place for the
  metallic and roughness maps.

## Alternatives considered

- **A conversion task in the shape worker**, with the mesh library it already has. The files
  would be artefacts like the others, but each download would wait for a worker that may be
  busy with a generation, and the simulated worker would need its own converter.
- **Converting in the control plane**, as the prototype's web service did. It would bring mesh
  code into the part of the system that was kept free of it.
- **Merging clips with Blender in the animation worker.** It would also give one FBX with every
  take, at the price of a second encoding of everything and of minutes instead of milliseconds.
