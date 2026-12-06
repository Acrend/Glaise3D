---
title: "ADR 0041: Without a token, only the names of this machine are served"
description: With the access gate open, the API answers only requests sent to localhost, a loopback address or a name the owner allowed, so that a page of another site cannot reach it through DNS rebinding.
sidebar:
  label: "0041 Host names"
---

**Status:** Proposed · would amend [0027](0027-one-token-opens-the-application-to-another-machine.md)
· **Date:** 2026-12-06

## Context

Without an access token the gate of [ADR 0027](0027-one-token-opens-the-application-to-another-machine.md)
is open: the control plane trusts whatever reaches it, because only this machine can. The only
check left was the one on writes: a request whose `Origin` names another host than its `Host`
is refused.

DNS rebinding defeats that check. A page of `attacker.example` is loaded from the attacker's
server; its name then resolves to 127.0.0.1. The browser takes the control plane for part of
that site: every request of the page carries `Host: attacker.example:7900` and
`Origin: http://attacker.example:7900`, which agree. The page could read the library and its
files, start jobs, delete creations, change the budget and overwrite the Hugging Face token.

The page cannot choose the `Host` header: the browser writes the name of the address bar.

## Decision

- **With the gate open, `Host` must name this machine.** Every route under `/api` answers 403
  (`forbidden`), reads included, unless the name in `Host` is `localhost` (also written
  `localhost.`), a loopback address (`127.0.0.0/8`, `[::1]`) or a name of
  `GLAISE_ALLOWED_HOSTS`, on any port. A `Host` that is not a name with an optional port is
  refused. A request without `Host` comes from a program, not a page, and passes.
- **`GLAISE_ALLOWED_HOSTS`** lists other names of this machine, comma-separated: a name of
  `/etc/hosts`, or the name of the service in a Compose network. `compose.yaml` adds `glaise`,
  which the browser and smoke tests use.
- **With a token, nothing more is checked.** The browser sends the session cookie only to the
  name it was given for, never to the attacker's.
- The interface and `/healthz` stay served under any name: they hold nothing private, and the
  interface explains the refusal in the user's language.
- The rule is a pure function of `glaise-core` (`access::host_allowed`).

## Consequences

- A person who opens the application under another name of this machine, without a token, sees
  a page that tells them to use `localhost` or to add the name to `GLAISE_ALLOWED_HOSTS`. That
  is a change for anyone who did so before: the API refuses them until they do.
- **A reverse proxy without a token must keep the browser's `Host`**, or check the names itself.
  A proxy that replaces `Host` with an allowed upstream name (`localhost`, `glaise`) hides the
  name the browser used, and this check can no longer protect the API from a page of another
  site. A proxy that opens the application to other machines needs a token anyway (ADR 0027).
- The Linux archive and the plain `docker compose up` are opened at `127.0.0.1` or `localhost`
  and need nothing.

## Alternatives considered

- **Check only writes, as the `Origin` check does.** A rebound page could still read the library
  and its files.
- **Ask for a token on the loopback address too.** Safe, and one more step for every person who
  runs Glaise3D on their own machine, which is the case the open gate exists for.
- **Allow the name the application is published on (`GLAISE_PUBLISHED_ADDRESS`).** With the gate
  open it is always a loopback address, which is allowed already.
