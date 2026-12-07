---
title: "ADR 0042: The budget is detected while no worker is busy"
description: The memory budget is read from the machine once no worker has been busy for a few seconds, not at the first sight of the card; until then a model job waits.
sidebar:
  label: "0042 Detection while idle"
---

**Status:** Accepted · **Date:** 2026-12-06

Amends [ADR 0024](0024-the-memory-budget-is-detected-and-models-are-managed-from-the-interface.md).

## Context

ADR 0024 detects the budget from what is free when the machine is first seen, counting what the
workers report holding as ours. The rig and animation workers run their model in a child
process and report 0 MiB. When the card is first seen during one of their jobs (the control
plane restarted mid-job), or when the user asks for a new reading (**Automatic**) during one, the
job's memory is counted as another program's, and the budget stays that low until the next
reading: full mode refused, or models refused outright.

Two details make "wait for idle workers" not quite enough. A worker keeps its reading of the
driver for two seconds, and the control plane polls twice a second, so the first idle poll can
still carry a reading taken during the job. And a busy worker that misses a poll has no status,
so it would look idle.

## Decision

- **The card is read once no worker has been busy for three seconds.** A worker last seen busy
  that misses polls counts as busy until it answers, or for a minute at most.
- **A new reading asked for during a job waits** the same way; the previous budget stays in force
  meanwhile.
- **Until the first reading, a model job waits** in the queue when a card is known, instead of
  starting without a plan. A chosen or configured budget is not affected.
- **The interface is told when a reading changes the budget**, by a `workers` event, even when no
  worker changed.

## Alternatives considered

- **Ask the workers for an uncached reading.** Exact, but a protocol change for a three-second
  wait.
- **Make the rig and animation workers report their child's memory.** Right in itself, and still
  wanted, but every other worker that may one day run a child process would have to as well; a
  reading taken while idle does not depend on it.

## Consequences

- After a restart during a long job, the first model job waits for that job to end. A download
  makes its worker busy too: a restart during a download delays the first job until it ends.
- Until that first reading the budget is absent, as it already was before the first card
  answered, and the interface shows it so.
