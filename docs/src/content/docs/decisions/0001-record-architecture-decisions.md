---
title: "ADR 0001: Record architecture decisions"
description: Decisions with lasting consequences are written down as numbered records with a status.
sidebar:
  label: "0001 Record decisions"
---

**Status:** Accepted · **Date:** 2026-12-04

## Context

Two maintainers and their coding agents work on this project asynchronously, mostly through GitHub.
A decision taken in a chat is invisible to the next person, and to the next agent, who then either
asks again or quietly decides otherwise.

## Decision

Every choice with lasting consequences is recorded as an architecture decision record (ADR) in
this directory: a dependency that shapes the design, a protocol, a storage format, a process.

- One decision per file, named `NNNN-short-title.md`, numbered in order.
- A record has a status: **Proposed**, **Accepted**, **Rejected** or **Superseded by NNNN**.
- A record is proposed, discussed and accepted through a pull request. Merging the pull request
  that sets the status to Accepted is the decision.
- An accepted record is not rewritten. To change course, write a new record that supersedes it.
- The [index](index.md) lists every record with its status.

Each record follows the same outline:

```markdown
**Status:** Proposed · **Date:** YYYY-MM-DD

## Context        What forces the decision: facts, constraints, measurements.
## Decision       What we do, stated so that it can be checked.
## Consequences   What becomes easier, what becomes harder, what must follow.
## Alternatives considered   What else was on the table and why it lost.
```

## Consequences

- Anyone, human or agent, can find out what was decided and why before touching the code.
- Changing direction costs one more file. That friction is intended.
- Records can go stale. The index is reviewed at each minor release.
