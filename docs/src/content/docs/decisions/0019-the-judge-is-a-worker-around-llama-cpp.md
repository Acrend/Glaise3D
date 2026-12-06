---
title: "ADR 0019: The judge is a worker around llama.cpp, and it advises"
description: Quality review is a task like any other - a worker starts llama.cpp's server with a vision model, asks it to fill a form, and hands back marks that never discard anything.
sidebar:
  label: "0019 Judge"
---

**Status:** Accepted · amended by 0020 and 0029 · **Date:** 2026-12-05

## Context

A generation can fail quietly: a hand with six fingers, a subject cut by the frame, a back that
repeats the front. The prototype had local vision models look at each result and mark it, and
the [origins report](../history/origins.md) keeps what that taught:

- The marks help to choose between results, and they are wrong often enough that nothing may be
  decided by them alone.
- A vision model for llama.cpp, asked to fill a form whose shape the server enforces, answers
  with usable JSON every time. Free text did not.
- Models loaded and unloaded inside one long-lived Python process leaked memory. A model that
  lives in its own process gives all of it back when the process ends.

The rewrite needs the same service without the prototype's coupling: there, the criteria lived in
the web server and the judge worker was a thin pipe to the model.

## Decision

1. **A review is the result of a task.** The first one is `image.review`: it takes the path of a
   picture, optionally what the picture was asked to show, and the language to write in. Its
   result has no file. It carries a `Review` in its metadata, under the key `review`: a mark from
   0 to 100, a mark from 0 to 10 and a finding for each criterion, a list of defects with their
   severity, and two short texts. The shape of a `Review` is part of the protocol
   (`glaise_protocol::review`), like every shape two components exchange
   ([ADR 0006](0006-typed-worker-protocol.md)).
2. **A review job joins the creation of what it judged**, by the rule of
   [ADR 0018](0018-a-creation-is-a-line-of-jobs.md): it names the picture's file. It is listed,
   opened and deleted like the other jobs of the line. Nothing new is stored.
3. **The judge advises, it never discards.** No component hides, refuses or deletes a result
   because of its mark. The interface says so where it shows a mark. A person may ask for the
   library with the best marks first: that order is the only use the control plane makes of a
   review, and pictures that were never reviewed stay in the list, after the others.
4. **The criteria and the questions belong to the worker**, the overall mark follows one rule.
   The worker owns what needs judgement about a model (which criteria, with which weight, in
   which words). The rule that turns the marks into one mark is written once in `glaise-core`
   and mirrored, with the same examples, in the worker: the weighted mean of the criteria that
   apply, brought to 100, capped at 65 by a major defect and at 35 by a blocking one. A good
   mean must not drown one serious defect.
5. **The model runs in llama.cpp's server, started by the worker.** The worker starts
   `llama-server` as a child process when the model is loaded and stops it when the model is
   unloaded or parked. The answer is constrained to a JSON Schema. llama.cpp is compiled in the
   image at a pinned commit, once for the three GPU generations
   ([ADR 0010](0010-gpu-images-built-once.md)).
6. **One model to start with: Qwen3.5 9B, 8-bit, at a pinned revision** (Apache-2.0, which allows
   commercial use). It is the smallest of the three judges the prototype ran: it holds about
   10.5 GB of VRAM, a review takes about 3 seconds once it is loaded and about 9 from cold, and
   its files are public. It is also the least sharp of the three on small details: on clean
   pictures it gives full marks easily, and it did find a subject cut by the frame.

## Consequences

- The judge needs no machine-learning library in Python: the worker is a few hundred lines on
  the SDK, and its image holds llama.cpp, Pillow and the Hub client.
- Unloading is certain. There is no parked state either: after `park` nothing is left in RAM,
  and the next load reads the files again, from the operating system's cache when they are
  still there.
- The worker cannot report how much VRAM the child process uses: the figures of its manifest
  are measured once from outside and declared. Per-process accounting from the driver is
  already planned ([performance](../architecture/performance.md)).
- A review costs a model swap on a machine where the image model and the judge do not fit
  together. Reviewing in batches, after the pictures, is how the scheduler will make that
  cheap; today each review is one job asked by the user.
- A criterion that cannot apply is not put to the model: without a prompt there is no
  fidelity to judge, and the model, asked anyway, marked it. The criterion stays in the review,
  without a mark.
- Texts of a review are written by the model in the language asked for. Criteria are named by
  stable keys and translated by the interface; severities are a closed list.
- Reviewing a 3D model needs pictures of it from several sides (the prototype rendered boards
  of six views). That is another task of this worker, not done yet. So are a second opinion
  from another model family and duels between two results.
- Marks are comparable only between reviews of the same model at the same revision: both are
  pinned, and the identity card of a review names the model.
