---
title: "ADR 0043: A worker answers only the control plane"
description: Workers have no access control; they listen on this machine only by default and refuse what a web page can send, an Origin header or a body that is not JSON.
sidebar:
  label: "0043 Workers answer the control plane"
---

**Status:** Accepted · **Date:** 2026-12-07

Completes [ADR 0006](0006-typed-worker-protocol.md) (the worker protocol) and
[ADR 0016](0016-worker-sdk-without-dependencies.md) (the SDK).

## Context

A worker has no access control. Its operations replace the Hugging Face token, start downloads
of several GB, delete model files, run, cancel, park and unload. Inside Compose that was safe:
the worker ports are not published. A worker run on the host, as the contributor guide shows,
listened on every address and parsed JSON whatever the `Content-Type`. A page of any site could
then call it from the user's browser with `fetch(..., {mode: "no-cors"})`, which needs no
preflight for a `text/plain` body or a body-less POST. The security review of 7 December 2026
did it live against the demo worker and the simulated worker.

## Decision

- **A worker refuses what a web page can send.** Any request with an `Origin` header answers
  403 (`forbidden`): browsers add it to every write a page sends to another site, and the
  control plane never sends one. A POST that carries a body (by length or in chunks) or a
  `Content-Type` that is not `application/json` answers 415 (`invalid_params`): a page can send
  a body without a preflight only as text, a form or a file, and a worker answers no preflight.
  A POST with neither, as the control plane sends `cancel`, `park` and `unload`, passes.
- **Every worker applies it**: the SDK before any operation, the simulated worker as a
  middleware. The worker protocol document, generated from the simulated worker, lists 403 on
  every operation and 415 on every POST.
- **A worker listens on `127.0.0.1:8000` unless told otherwise** (`GLAISE_WORKER_LISTEN`). The
  worker images and the Compose files set `0.0.0.0:8000`, since the control plane reaches the
  workers over the Compose network, whose worker ports are never published. The demo launcher
  sets a loopback port per worker.

## Consequences

- A page can no longer write to a worker, even one on the host. A plain link to a `GET` route
  (`status`, `manifest`) still reaches a worker, and a page that turns its own name into
  127.0.0.1 (DNS rebinding) could read those answers: a worker's port must stay reachable by the
  control plane alone. A `Host` check, like the one proposed for the control plane in ADR 0041,
  would close that too.
- A worker started outside the images without `GLAISE_WORKER_LISTEN` is reachable from this
  machine only: a control plane in a container, or elsewhere, needs the variable set.
- Any other client of a worker (a test, a script) sends `Content-Type: application/json` with a
  body and no `Origin`.

## Alternatives considered

- **A shared secret between the control plane and the workers.** It would protect a worker on a
  network as well, at the price of a secret to generate, store and pass to six containers. The
  workers have no reason to be on a network the control plane does not share.
- **Keep listening on every address and only check the headers.** A worker on the host would
  then be open to the local network without any check of who calls it.
