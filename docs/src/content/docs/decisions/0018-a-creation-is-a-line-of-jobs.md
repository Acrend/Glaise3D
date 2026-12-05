---
title: "ADR 0018: A creation is a line of jobs"
description: The library is read from the jobs themselves - each job records the job it was made from, and a creation is a first job with everything made from it.
sidebar:
  label: "0018 Creations"
---

**Status:** Accepted · **Date:** 2026-12-05

## Context

The application must show a library: each picture with the 3D models made from it, and each model
with its exports, later its rigs and animations. The prototype kept that in JSON files beside the
models, in several formats that drifted apart, and it could not answer "what was this made from?"
for everything.

[ADR 0008](0008-sqlite-metadata-files-artefacts.md) puts metadata in SQLite and foresaw one table
per kind of thing (creations, generations, exports, rigs). Two facts suggest something smaller:

- Everything in the library is already the result of a job, including a picture brought by the
  user, which is recorded as a job of the task `image.import`.
- A job that works on a file names that file in its parameters, and every file of a job lives in
  that job's folder, `jobs/<id>/`. The parameters therefore already say which job a job builds on.

## Decision

1. **A job records the job it was made from** (`parent`) and **the creation it belongs to**
   (`creation`: the identifier of the first job of its line, its own when it has no parent).
2. **The control plane finds the parent by itself** when a job is created: it is the job that
   wrote the first file the parameters name (the rule is a pure function, `glaise_core::lineage`).
   No task is known by name, so a new kind of worker joins the library without a change here.
3. **A creation is not stored anywhere else.** It is the set of jobs that share one `creation`
   value, read with a query: no creation table, nothing to keep in step.
4. **Deleting a job deletes everything made from it**, records and files. Deleting the first job
   deletes the creation. It is refused while one of those jobs is queued or running.

5. **The library lists the creations that have a picture or may still get one.** A first job that
   failed or was cancelled left nothing to build on: it stays in the list of jobs, from where it
   can be deleted, and is not shown as a creation.

The public API exposes this as `parent` and `creation` on every job, `GET /creations` (with a text
search over the first job's prompt or file name, filters and an order), `GET /creations/{id}` and
`DELETE /jobs/{id}`. The filters read what every job already records: a picture was brought when
the control plane itself is the worker of the first job, and a creation has a 3D model when one
of its finished jobs has an artefact of role `model`. No task is named there either.

## Consequences

- One kind of record. The history, the queue and the library are three readings of the same
  table, and a result can always be traced back to what it was made from.
- The library needs no migration when a new stage arrives (rig, animation): their jobs name the
  file they work on, like the others.
- Names given by the user, favourites, tags or notes have no place yet. When they come they need
  a table of their own, keyed by the creation: this decision does not prevent it.
- A job made from the files of several jobs (assembling pieces) has one parent only, the first
  named. Recording several parents will need a link table; no task needs it today.
- The link is made once, at creation. If a worker's parameters named a file in another way than
  by its path, the job would start a creation of its own: paths relative to the data directory
  are part of the protocol, so this is a rule for worker authors rather than a risk.
- Jobs stored before this decision are linked when the database is opened.

## Alternatives considered

- **Tables per kind, as ADR 0008 listed them.** More to design and to keep consistent with the
  jobs, for no question the two columns cannot answer today.
- **Let the client say what the parent is.** Simpler to implement, but the lineage would then be
  what a client claimed, and every client would have to get it right.
- **Derive the lineage at each read from the parameters.** Nothing stored, but every listing
  would parse every job, and deleting a line would need the same walk without an index.
