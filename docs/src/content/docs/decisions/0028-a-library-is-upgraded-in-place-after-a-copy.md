---
title: "ADR 0028: A library is upgraded in place, after a copy"
description: A newer version opens the library of an older one by migrating it forward, after a copy of the database; an older version refuses a library written by a newer one.
sidebar:
  label: "0028 Upgrading a library"
---

**Status:** Accepted · **Date:** 2026-12-05

## Context

People keep their library in one data volume: the database and the files of every job
([ADR 0008](0008-sqlite-metadata-files-artefacts.md)). Version 0.9 promises that a newer
Glaise3D opens the library of an older one. Until now the promise rested on habit: migrations
were applied when the database opened, and a file written by a newer version was accepted without
a word, which would let an older version read columns it does not know and write rows the newer
one cannot read.

A migration that goes wrong on real data is the one way to lose a library. Nothing in the
application can undo it.

## Decision

- **Migrations only go forward.** Each one is an entry of the list in `store.rs`, runs in one
  transaction together with the new step number, and is never edited once a release has shipped.
  A change of mind is a new migration. There is no migration back: going back means restoring
  the copy.
- **A library written by a newer version is refused.** When the step number kept in the file is
  higher than the number of migrations this version knows, opening fails with an error that
  names both numbers and says to install that version or restore a copy. The file is not
  written to, and the application exits with an error.
- **An older library is copied before it is migrated.** When a file that already has data
  (step 1 or more) needs migrations, SQLite's own `VACUUM INTO` writes
  `glaise.db.before-step-N` beside it, where N is the first step about to be applied. A plain
  file copy is not used: a database in write-ahead mode keeps recent changes in a second file.
  A fresh database gets no copy. If the copy cannot be made, nothing is migrated and the
  error says why.
- **The two most recent copies are kept**, the highest step first; older ones are deleted. A
  copy is a complete database, so it costs the size of the database, not of the data volume:
  the files of the jobs are never copied.
- **Every upgrade is proved by a test** that builds the library as a released version left
  it, by applying only the migrations that existed then, and opens it with the current code.

## Consequences

- An upgrade needs free space for one more copy of the database, a few megabytes for a large
  library.
- The files of the jobs are not copied: a migration must never delete or move them. A person
  who wants everything back makes a full backup of the volume
  ([Upgrading](../guide/upgrading.md)).
- Going back to an older version is a manual operation on the volume, described in the guide.
- The test of an old library must grow with each release that changes the schema, or at least
  keep passing: it pins what a library of 0.5.0 looks like.

## Alternatives considered

- **Migrate without a copy, as before.** Simple, and one bad migration is the loss of a
  library.
- **Copy the whole data volume.** Complete, and doubles the disk use of a library that holds
  tens of gigabytes of models.
- **Reversible migrations.** Each one written twice and the second never tested on real data;
  a restored copy is simpler and certain.
- **Accept a newer library, read-only.** Looks kind; an older version cannot know which
  columns it must not trust.
