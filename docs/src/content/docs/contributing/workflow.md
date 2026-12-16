---
title: Working together
description: How humans and coding agents propose, review and merge changes in this repository.
sidebar:
  order: 1
---

The owner and their coding agents work here, mostly through GitHub. The rules are written so that a
second maintainer can join: they are the same for everyone and are short on purpose. The canonical
summary is [`AGENTS.md`](https://github.com/Acrend/Glaise3D/blob/main/AGENTS.md) at the root of the
repository.

## From idea to merge

```mermaid
flowchart LR
  I["Issue<br/>task, bug or proposal"] --> B["Branch<br/>from main"]
  B --> P["Pull request<br/>Conventional Commit title"]
  P --> C{"CI / ok<br/>PR title / conventional"}
  C -- red --> B
  C -- green --> R["Review"]
  R --> M["Squash-merge<br/>into main"]
  M --> RP["Release<br/>when the owner pushes a tag"]
```

1. **Issue first.** Work starts from an issue so that it is visible before it is written. The
   *Task* form asks for context, outcome and acceptance criteria: enough for someone, or an agent,
   with no other context to finish it.
2. **Branch from `main`**, named after the change: `feat/model-viewer`, `fix/queue-order`,
   `docs/hardware-tiers`.
3. **Run `task ci`** before pushing. CI runs the same tasks.
4. **Open a pull request** with a Conventional Commit title and the template filled in, including
   what was *not* tested.
5. **Review.** The reviewer reads the change, not only the green check.
6. **Squash-merge.** The title becomes the commit on `main`. The branch is deleted.

`main` is always releasable. Nobody pushes to it directly, maintainers included. This is the
GitHub flow: no other long-lived branch. A release is a tag that the owner alone pushes
([releases](releases.md)).

## Pull-request titles

```text
<type>(<optional scope>): <subject>
```

| Type | Use it for | Counts as | Next version |
| --- | --- | --- | --- |
| `feat` | A new capability | a change for users | minor |
| `fix` | A bug fix | a change for users | patch |
| `perf` | A measured speed or memory gain | a change for users | patch |
| `revert` | Reverting an earlier change | a change for users | patch |
| `docs` | Documentation only | upkeep | none |
| `refactor`, `test`, `build`, `ci`, `chore` | No change in behaviour | upkeep | none |

A breaking change adds `!` before the colon, which makes the next version a major one, and
explains the migration in the description.
Suggested scopes: `server`, `protocol`, `ui`, `worker-sdk`, `worker-image`, `worker-shape`,
`worker-judge`, `worker-rig`, `worker-animation`, `worker-assembly`, `docker`, `docs`, `ci`,
`deps`.

```sh
task lint:pr-title -- "feat(server): keep the queue order after a restart"
```

## Working with coding agents

- **An agent is a contributor, not an exception.** Its pull requests pass the same checks and the
  same review. The person who started it is the author and answers for the change.
- **Give agents tasks, not vibes.** An issue written with the *Task* form is the brief.
- **Agents read before they write:** `AGENTS.md`, then the decision records that touch the area.
- **Say what was automated.** The pull-request template asks which parts an agent wrote.
- **Agents never get broader rights than the task needs.** A token given to an agent is limited
  to this repository and to the permissions of an ordinary contributor.

## Decisions

A change with lasting consequences comes with a [decision record](../decisions/index.md) in the
same pull request, or in an earlier one if it needs discussion. Reviewers may ask for one.

## Documentation site

The documentation lives in `docs/src/content/docs/` and is built with Astro Starlight. The
English and French home pages share the landing in `docs/src/landing/`. See the
[documentation record](../decisions/0013-documentation-with-astro-starlight.md#landing-page)
for the landing files and the source of its measurement figures.

The documentation pages take the fonts and the palette of the landing from
`docs/src/styles/custom.css`: Starlight's colour variables for both themes, then a few rules for
titles, tables and asides.

## Labels

| Label | Meaning |
| --- | --- |
| `task`, `bug`, `proposal` | Kind of issue, set by the issue forms |
| `needs-triage` | New, not yet looked at by a maintainer |
| `ready` | Specified well enough to be picked up |
| `blocked` | Waiting on something named in a comment |
| `area: …` | Part of the project, matching the scopes above |
