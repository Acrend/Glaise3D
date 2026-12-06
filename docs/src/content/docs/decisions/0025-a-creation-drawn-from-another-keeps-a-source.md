---
title: "ADR 0025: A creation drawn from another keeps a source, and a character is assembled by a worker of its own"
description: An edited picture, a character taken from a photograph and a piece of a character are creations of their own that remember where they come from; placing and merging pieces is the work of a CPU worker without a model.
sidebar:
  label: "0025 Pieces and assembly"
---

**Status:** Accepted · **Date:** 2026-12-05

## Context

Version 0.6.0 brings what the prototype called pieces and assembly: a picture edited by an
instruction, a character redrawn from a photograph, a character split into pieces that each
get their own 3D model, and those models put back together as one.

Until now a job given a file of another job became its child and joined its creation
([lineage](../architecture/protocol.md)): a 3D model under its picture, a rig under its model.
Deleting a job deletes its children. Neither fits a picture drawn from another picture. An
edit of a picture is not a variant of it: the prototype listed it as an entry of its own, and
nobody expects the head of a character to disappear with the sheet it was drawn from.

Placing pieces and merging them is in-house geometry: numpy, a mesh library and a picture
library. It needs no model and no GPU, and takes seconds.

## Decision

- **A task may start a creation.** A worker says so in its manifest (`starts_creation`). A job
  of such a task that is given a file of another job gets no parent: it is the first job of a
  new creation and keeps the other job as its `source`. The source may be deleted without it,
  once it has read the source's file: while it waits or runs, the deletion is refused (see
  [the API](../architecture/protocol.md)).
  The library can be narrowed to the creations drawn from one job.
- **The sentences live in the image worker.** Editing, the views of a character and the pieces
  are tasks of the image worker (`image.edit`, `image.character`, `image.view`, `image.piece`):
  the exact sentences the model was tuned with, the size rules and the choice of a key colour
  are in one place, tested, and the same for the interface and for any other client. The other
  views of a character (`image.view`) stay in the creation of its front picture.
- **Each piece is a creation.** It gets its 3D model like any picture, with the same task and
  the same settings.
- **Assembly is a worker of its own**, on the CPU lane, without a model: `assembly.place`
  computes where each piece goes and answers with a file; `assembly.merge` writes one GLB with
  one mesh and one atlas. Both are given the picture of the whole character, so the merged
  model is a 3D model of that character's creation: it is rigged, animated and downloaded like
  any other.
- **The interface holds the placement between the two.** What a person moves by hand is sent
  with the merge, as one matrix per piece. Nothing is stored in between but the draft in the
  browser.
- **A parameter may be a list of objects.** The pieces of a character are given as one: the
  worker SDK accepts a dataclass as the type of a parameter or of the items of a list, describes
  it in the schema of the task and checks it like the rest, a path inside it included. The
  control plane still reads only the top-level paths to find what a job was made from.

## Consequences

- Deleting a picture leaves what was drawn from it; their `source` then names a job that no
  longer exists, and a client must say so instead of failing.
- A fifth kind of worker without a GPU joins the stack; the demo simulates it like the others.
- The placement rules were tuned by the prototype on a handful of characters. They are ported
  as they are, with their thresholds, and are expected to need the same care here.
- A merged model has no latent: it cannot be exported again with another setting, only merged
  again.

## Alternatives considered

- **Keep one creation and tell pictures apart by task.** The interface would have to know
  which children are variants and which are other subjects, and deletion would need an
  exception per task.
- **Place and merge in the browser.** Merging is feasible there; the automatic placement reads
  several million surface samples and correlates pictures, and belongs with the code it was
  tuned with. It would also not exist for a client of the API.
- **Put assembly in the shape worker.** It would wait behind 3D generations and force a model
  that weighs gigabytes to be accounted for around work that needs none.
