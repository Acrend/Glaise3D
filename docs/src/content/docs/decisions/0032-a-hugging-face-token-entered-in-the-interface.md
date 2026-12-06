---
title: "ADR 0032: A Hugging Face token entered in the interface"
description: The user can give the workers a Hugging Face token from the Models window; the control plane keeps it in a private file of the data folder and sends it to the workers with their configuration.
sidebar:
  label: "0032 Hugging Face token"
---

**Status:** Proposed · **Date:** 2026-12-06

## Context

Some models are gated on the Hugging Face Hub: DINOv3 (read by TRELLIS.2), RMBG-2.0, FLUX 3
Klein. The Hub lists their files to anyone and hands them over only to an account that accepted
their terms, with a token. Until now the only way to give the workers one was the environment
variable `HF_TOKEN`, passed by `compose.gpu.yaml` to some of them before the application was
started. A person who meets the refusal in the interface has to stop everything, edit a
command line and start again, and nothing in the interface says so.

## Decision

- **The token can be entered in the Models window**, in a section that explains in three steps
  what to do (accept the terms of the model, create a token of type "Read", paste it) and says
  where the token is kept. A model whose download was refused offers a link to that section.
- **Three routes** of the public API, behind the access gate like the others:
  `GET`, `PUT` and `DELETE /api/v1/settings/hugging-face`. They say whether a token is set and
  where it comes from (`interface` or `environment`). **No route ever returns the token**, and
  it is never written to a log, an error or an event: the type that carries it prints
  `<redacted>` when formatted.
- **It is kept in a file of its own**, `secrets/hugging-face-token` in the data directory of the
  control plane, written through a temporary file and a rename, with mode 0600 (the folder is
  0700).
- **The workers learn it through `config`.** The `config` request of the worker protocol gains
  `hugging_face_token` (still protocol 1.3, which is not released). The control plane sends the
  stored token with every `config`, and sends one to every reachable worker right after a save
  or a removal. A `config` without the field makes the worker forget the token it had: it goes
  back to what `huggingface_hub` finds in its environment.
- **The environment stays the default.** When nothing is stored, the interface reports
  `environment` if the control plane itself has a non-empty `HF_TOKEN` (`compose.gpu.yaml` now
  passes it to the control plane too), and the workers keep using their own variable.

## Consequences

- A person can unlock a gated model without leaving the application.
- **The file is a secret at rest.** Whoever can read the data folder can read the token, as
  they can read the library. Backups of the folder as a whole carry it. A token of type "Read"
  can only read what its account may read, and can be revoked on the Hub at any time.
- The token leaves the control plane only towards the workers, on the internal network of the
  application, in a request body. The connection is as private as the rest of the traffic
  between the containers; it is not encrypted (see
  [0027](0027-one-token-opens-the-application-to-another-machine.md) for the same limit on the
  way to the browser). Someone who reaches the interface can replace
  or remove the token, as they can do anything else there; the access gate is what limits that.
- A worker that was busy or unreachable when the token changed is told as soon as it can be, and
  no job starts on a worker that has not been told.
- The protocol gains one optional field in a request and, in the manifest, an optional
  `access_url` per model, which the interface uses to link the page where the terms are accepted.

## Alternatives considered

- **In SQLite, with the other settings.** Simple, but the database is copied by the upgrade
  backup ([0028](0028-a-library-is-upgraded-in-place-after-a-copy.md)) and exported by users who
  share their library; a secret must not travel with them.
- **An encrypted store.** The key would have to live next to the data, or be asked for at every
  start; the first adds nothing against someone who reads the folder, the second breaks starting
  the application unattended. Not worth the code for a read-only token.
- **Only the environment variable, better documented.** Keeps the code small, but leaves the
  person who meets the refusal with a restart, and the variable is also visible to every process
  of the container.
- **Sending the token to the workers with each job.** It would end up in job records, which are
  stored and exported. `config` is not recorded.
