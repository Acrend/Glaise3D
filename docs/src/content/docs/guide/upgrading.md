---
title: Upgrading
description: How to move to a new version of Glaise3D without losing the library, where the copy of the database is kept, and how to go back.
sidebar:
  order: 5
---

Your library (the database and the files of every job) lives in the Docker volume
`glaise3d_data`. A new version opens the library of an older one; it is the rule of
[ADR 0028](../decisions/0028-a-library-is-upgraded-in-place-after-a-copy.md).

## Upgrade

1. Stop the application: `docker compose down`. The volume stays.
2. Get the new version: pull the new images with `docker compose pull`, or, if you build from
   the sources, `git pull`, then `docker compose build`.
3. Start it: `docker compose up -d`.

## What happens to the library

When the control plane starts, it compares the library with what it knows.

- **An older library** is copied first, then migrated forward. The copy is a file named
  `glaise.db.before-step-N` beside the database, in the root of the volume. The two most recent
  copies are kept. A library that is already up to date, or a new one, gets no copy. If the copy
  cannot be made (the disk is full, for example), nothing is changed and the log says why.
- **A newer library** (written by a later version, then opened by an older one) is refused. The
  application stops with a message that says the library is at a step this version does not
  know, and the file is not touched. Install that version again, or restore a copy.

The copy holds the database only: the list of jobs, their parameters and results. The pictures,
models and clips are plain files in `jobs/` and are never moved or deleted by an upgrade.

## Go back to the older version

Do this when a new version does not suit you. What you made with the new version after the
upgrade is lost from the database; its files stay in the volume and are no longer listed.

1. Stop the application: `docker compose down`.
2. See the copies: `docker run --rm -v glaise3d_data:/data alpine ls -l /data`.
3. Put the copy in place of the database. This command removes the current database and the
   two files SQLite keeps beside it, then renames the copy of step 4 (change the number to the
   copy you want):

   ```sh
   docker run --rm -v glaise3d_data:/data alpine sh -c \
     'rm -f /data/glaise.db /data/glaise.db-wal /data/glaise.db-shm &&
      cp /data/glaise.db.before-step-4 /data/glaise.db'
   ```

4. Start the older version: check out its sources or use its images, then `docker compose up -d`.

## Make a full backup

A full backup is a copy of the whole volume, files included. Stop the application first, so that
nothing is written meanwhile, and write the archive in the current folder:

```sh
docker compose down
docker run --rm -v glaise3d_data:/data:ro -v "$PWD":/backup alpine \
  tar czf /backup/glaise3d-backup.tar.gz -C /data .
```

To restore it into an empty volume:

```sh
docker run --rm -v glaise3d_data:/data -v "$PWD":/backup alpine \
  tar xzf /backup/glaise3d-backup.tar.gz -C /data
```

Do it before an upgrade if the library matters to you: the copy of the database does not hold
your files.
