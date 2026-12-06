---
title: "ADR 0004: Apache-2.0 for the code, model licences tracked as data"
description: The repository is Apache-2.0; the licences of the models and tools it drives are recorded as data and shown to the user.
sidebar:
  label: "0004 Licensing"
---

**Status:** Accepted · amended on 2026-12-06 (note below) · **Date:** 2026-12-04

## Context

The repository is public and had no licence. The application also drives third-party models and
tools whose licences vary widely: some are MIT or Apache-2.0, some allow commercial use only under
conditions, some forbid it. In the prototype, every export passes through at least one
non-commercial tool. The rig worker uses Blender as a Python module, which is under the GPL.

This record describes the project's intent. It is not legal advice.

## Decision

- **All code in this repository is under the Apache License 2.0.** Source files carry the line
  `SPDX-License-Identifier: Apache-2.0` instead of a long header.
- **Contributions are accepted under the same licence** (section 5 of the licence). There is no
  contributor licence agreement.
- **Third-party licences are data.** A registry lists each model and tool with its licence, a
  class (free, conditional, non-commercial), what the text requires and how to lift the
  constraint. The application shows, for each export, the tools that produced it and the most
  restrictive class among them. This keeps the prototype's rule: the most constrained tool decides.
- **Nothing third-party is relicensed.** Weights are downloaded by the user from their publisher.
  A container image is published only if the licences of everything inside it allow
  redistribution ([ADR 0010](0010-gpu-images-built-once.md)).

## Consequences

- The licence includes a patent grant and is compatible with GPLv3, so the rig worker's image,
  which contains Blender, can be distributed under terms compatible with both.
- The registry must be reviewed when a model is added or updated. Each entry records the date its
  licence was last read.
- A fully open chain remains a goal: every non-free dependency is flagged until it is replaced.

## Alternatives considered

- **MIT.** Equally permissive and shorter, but without a patent grant.
- **AGPL-3.0.** Protects against closed forks offered as a service. Rejected by the maintainers in
  favour of the widest possible reuse.

## Amendment (2026-12-06)

The mechanism was built differently from two sentences of the decision above.

- **No SPDX line in the source files.** The licence of the code is stated once, by the `LICENSE`
  file at the root of the repository.

- **No separate registry.** Each worker declares, in its manifest, the licence of every model it
  runs: its name, the address of its text, and whether commercial use is allowed, allowed under
  conditions or forbidden. The interface shows them in the Models window and on the identity card of
  a result, which says what may be done with it from the licences of every model of its line. What a
  licence requires and how to lift a constraint are not recorded as data.
