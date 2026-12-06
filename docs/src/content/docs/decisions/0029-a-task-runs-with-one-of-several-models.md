---
title: "ADR 0029: A task runs with one of several models, chosen by the request"
description: Worker protocol 1.3 lets a task list its models; the choice travels in the parameters of the job.
sidebar:
  label: "0029 Several models per task"
---

**Status:** Accepted · **Date:** 2026-12-06

## Context

The prototype let its user choose the model of each role: three image models, two 3D engines,
three background removers, three judges, two riggers, and lighter versions of a model (NF4,
NVFP4, GGUF). Its Models window listed them, with workflows that named a set of models. The
rewrite gave each task exactly one model, and its owner named this the main loss against the
prototype.

Most of the pieces existed already: a worker manifest lists several models, the status says
which one is held, files are fetched and deleted per model, and the SDK makes a resident model
leave when another one is asked for. The choice itself was missing.

## Decision

- **Worker protocol 1.3, additive.** A task lists the model ids it can run with (`models`);
  its `model` stays and is the default. A model declares a `role` (what it can stand in for),
  the model it is a lighter version of (`variant_of`), the name of that version (`variant`)
  and a one-sentence `summary`. A run request names the model to use. A 1.2 worker keeps
  working: it has one model and receives the request it always did.
- **The choice travels in the parameters of the job**, as the optional text `model`. It is
  stored with the job, so no storage format changes and "use these settings again" keeps the
  model. The rig task therefore names its input file `source_model`; the old name is still
  read when no rigger is chosen.
- **The control plane decides nothing about models.** A pure rule in `glaise-core` resolves
  the model of a job and refuses a choice the task does not list. The memory planner, the
  download step and the worker all use the resolved model.
- **A lighter version is a model of its own**, with its own files, licence, memory need and
  download size, so that the planner and the Models window treat it like any other.
- **A second model beside the main one is a parameter**, not a second `model`: the background
  removal of the shape task is the parameter `cutout` ([ADR 0030](0030-shape-cutout-choice.md)).
- **Workflows and the choice per role live in the interface.** A workflow is a named set of
  model ids resolved against what the workers declare; it is shown only if every model it
  names is declared. The chosen model of a role is saved in the browser and sent with each job.

## Alternatives considered

- **One worker per model.** No protocol change, but two image models would be two processes
  that the planner sees as unrelated, and each alternative would be a container to start.
- **A top-level `model` field on the job.** Cleaner to read, but it needs a new column, an
  upgrade of every library ([ADR 0028](0028-a-library-is-upgraded-in-place-after-a-copy.md))
  and a second path for "use these settings again".
- **A catalogue of workflows in the control plane.** It would let a script apply a workflow,
  but a workflow changes nothing a job cannot say itself. It can move there later.

## Consequences

- A worker author adds a model by declaring it and listing it on a task; the SDK adds the
  choice to the schema of the task and removes it from the parameters.
- The memory figures of a model must be honest for each version, since the planner trusts
  them. A version that was never measured says so in its declaration.
- The choice per role is per browser. Two people on one installation may use different models,
  and the models then take turns in memory.
- This amends [ADR 0006](0006-typed-worker-protocol.md): the protocol is still typed and
  generated from the Rust types, now at version 1.3.
