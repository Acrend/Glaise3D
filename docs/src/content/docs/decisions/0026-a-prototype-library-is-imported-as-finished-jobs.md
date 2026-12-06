---
title: "ADR 0026: A prototype library is imported as finished jobs"
description: The items of a library of the prototype become creations whose jobs carry the names of the tasks that make the same thing here, with their files copied; the library of the prototype is only read.
sidebar:
  label: "0026 Library import"
---

**Status:** Accepted · **Date:** 2026-12-05

## Context

People who used the prototype have a library: pictures, their 3D models, rigs and clips, one
folder per item with a description file. Version 0.8.0 must open it in the new application.

The two applications do not store the same things. The prototype kept one record per item,
with lists inside; here everything is a job, linked to the job it was made from
([ADR 0008](0008-sqlite-metadata-files-artefacts.md)). The files themselves (PNG, GLB, FBX) are
the same kinds of files.

## Decision

- **The control plane imports, on request.** It is given the folder of the library by
  configuration (`GLAISE_PROTOTYPE_LIBRARY`, mounted read-only), says through the API how many
  items it holds and how many are here, and imports a few items per request so that a client
  can show progress and stop.
- **An item becomes jobs that have already succeeded**, carried out by the control plane
  itself, with the task names of the workers that make the same thing: the picture, each
  exported 3D model under it, each rig under its model, each clip under its rig. Everything
  the interface does with a result (viewing, downloading, rigging, animating, reviewing) then
  works on an imported one without a special case. What the prototype knew and this
  application has no field for stays in the facts of the result.
- **Files are copied** into the folders of the jobs. The library of the prototype is never
  written to, and deleting an imported creation deletes only the copy.
- **An item is imported once**: its identifier in the prototype is kept with its picture.
  Pieces and edits are imported after the items they were drawn from and point to them
  ([ADR 0025](0025-a-creation-drawn-from-another-keeps-a-source.md)).
- **The rule is a pure function** of the description of an item; the server only copies and
  stores.

## Consequences

- An imported library takes its size on disk a second time.
- The latents of the prototype are not imported: an imported 3D model cannot be exported again
  with another setting. Its picture can be sent to the 3D step again.
- Marks of quality reviews, measures of rigs and clips, comparisons and benches are not
  imported: they were made with other models and other scales.
- Imported pictures count as brought by the user in the filters of the library.

## Alternatives considered

- **Read the library of the prototype in place.** No copy, and two formats to support for
  ever; a deletion here would have to write there.
- **New task names for imported things** (`model.import`, `rig.import`). Honest about the
  origin, and every screen would need to learn them.
- **A separate command-line tool.** Simpler to write; the person who has a library is the one
  least likely to open a terminal.
