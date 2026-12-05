---
title: "ADR 0022: A chain is steps carried by a job"
description: One request can ask for a picture, then its 3D model, its rig and its clips - each job carries the steps that follow its success, and the control plane creates them.
sidebar:
  label: "0022 Chains"
---

**Status:** Accepted · **Date:** 2026-12-05

## Context

Until now every stage was asked for by hand: wait for the picture, ask for the 3D model, wait,
ask for the rig, wait, ask for each clip. The prototype had one switch that did it all, and its
users left the machine alone meanwhile. That switch must come back.

Two facts shape the answer:

- A stage takes minutes. The page may be closed, reloaded or opened on another machine before
  the chain ends, so the chain cannot live in the interface.
- A job already names the file it works on in its parameters, and that is how it is linked to
  the job it was made from ([ADR 0018](0018-a-creation-is-a-line-of-jobs.md)). A chain only has
  to say which file of a finished job goes into which parameter of the next.

## Decision

1. **A job may carry steps** (`then`). A step is a job to create when the job succeeds: a task,
   its parameters, the role of the artefact it is given and the name of the parameter that
   receives it. A step carries its own steps, so a chain is a small tree: a picture, then a
   model, then a rig, then five clips side by side.
2. **The control plane carries the steps out** when the job succeeds: one new job per step, with
   the path of the file it asked for. The new job is an ordinary job: queued, scheduled, linked
   to its parent by that path, cancellable, deletable. The rule that builds it is a pure
   function, `glaise_core::chain`, and names no task.
3. **Nothing follows a job that failed, was cancelled or was interrupted.** Its steps are kept
   with it, for the record, and never run.
4. **A step that cannot run is a failed job that says why**: the finished job has no file of the
   role asked for, or no reachable worker offers the task. The person who asked sees where the
   chain stopped.
5. **A plan is checked when it is asked for**: at most 32 steps in all, parameters that are
   objects, and tasks that a worker offers at that moment.

The public API exposes this as `then` in the body of `POST /jobs` and on every job that still
has steps.

## Consequences

- The switch of the interface is one request. The same request serves a script: a batch of
  characters can be queued with `curl` and left to run.
- What follows a job is visible on the job before it runs, so the interface can say "then a 3D
  model, a rig and five clips".
- A consent cannot be given by a chain on the user's behalf. A clip step whose model was never
  downloaded fails with `model_missing`, and the consent screen of
  [ADR 0021](0021-rig-and-animation-workers.md) is shown on that failed job as on any other.
- The steps of a job cannot be changed once it is created. Stopping a chain means cancelling
  the job that is waiting or running; the jobs already finished stay.
- A step is given one file. A task that needs the files of several jobs (assembling pieces)
  cannot be a step yet.
- The parameters of a step are checked by its worker only when the step becomes a job: a wrong
  setting three stages down is found late. The interface builds its plans from the same
  functions as its single requests, which keeps that risk small.

## Alternatives considered

- **Let the interface chain the requests.** Nothing to add to the control plane, but the chain
  stops when the tab closes, and two open tabs would both continue it.
- **A pipeline task that runs every stage as one job.** One job to watch, but the stages belong
  to different workers and different models: it would need a worker that drives the others, and
  the library would lose the separate picture, model and rig it is built on.
- **A workflow engine with conditions and joins.** Far more than the one-file-to-the-next chain
  that every stage needs today.
