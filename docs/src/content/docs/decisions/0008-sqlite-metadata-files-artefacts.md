---
title: "ADR 0008: SQLite for metadata, files for artefacts"
description: Jobs, the library index and settings move into SQLite; images, meshes and textures stay plain files.
sidebar:
  label: "0008 Storage"
---

**Status:** Accepted · **Date:** 2026-12-04

## Context

The prototype keeps one JSON record per creation, a settings file, and the job queue in memory. A
restart loses the queue. Listing the library reads every record. The job runner and the HTTP
handlers write the same files without transactions.

## Decision

- **SQLite**, one file in the data directory, holds everything that is metadata: jobs, creations,
  generations, exports, rigs, animations, evaluations, settings, memory measurements.
- **Artefacts stay files** in a documented layout: images, GLB meshes, latents, textures. The
  database stores their relative paths.
- **Schema migrations** are embedded in the binary and applied at start-up.
- **Nobody is locked in.** `glaise export` writes a creation as a folder of files plus a JSON
  record; `glaise import` reads such a folder, and a prototype library.

## Consequences

- The queue survives a restart; an interrupted job is reported as interrupted.
- Search, filters and sorting become queries.
- A backup is the data directory, copied while the application is stopped, or an export.
- The choice between the `sqlx` and `rusqlite` crates is left to the implementation; both were
  actively maintained in December 2026.

## Alternatives considered

- **Keep JSON files.** Transparent and easy to edit by hand, but no transactions and no queries.
- **PostgreSQL.** A server to run and administer, for a single-user local application.
- **An embedded key-value store.** No ad-hoc queries; the library needs them.
