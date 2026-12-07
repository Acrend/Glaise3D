---
title: "ADR 0027: One token opens the application to another machine"
description: The control plane itself asks for one token chosen by the owner when it is reached from another machine, limits wrong tries, refuses writes sent by other sites, and refuses to start reachable without a token.
sidebar:
  label: "0027 Access gate"
---

**Status:** Accepted · amended by
[0041](0041-without-a-token-only-the-names-of-this-machine-are-served.md) · **Date:** 2026-12-05

## Context

Glaise3D has no accounts: one person runs it on their own machine, and it listens on the
loopback address. People still want to open it from a phone or a laptop on the same network,
while the GPU machine sits in another room. Anyone who reaches the application can start jobs,
download models and delete the library, so opening it must not be an accident.

The prototype put a second container in front of its gateway for this: a reverse proxy with one
token, a limit on wrong tries and a refusal of writes sent by other sites. It worked, and it was
one more image to build, configure and keep in step with the routes of the gateway.

## Decision

- **The control plane is the gate.** No second container. The rules are pure functions in
  `glaise-core` (`access`); the server applies them to every request under `/api/v1`.
- **One token, chosen by the owner**, given as `GLAISE_ACCESS_TOKEN`: sixteen characters at
  least. Without it the gate is open, as before.
- **Never reachable by accident.** The address the application is published on is a setting
  (`GLAISE_BIND`, `127.0.0.1` by default) that the control plane is told. It refuses to start
  when that address is not a loopback address and no token is set, and says why. Not told,
  it goes by the address it listens on, which in a container is every address: the image
  started by hand without a token stops too.
- **The token is given once, then a session stands for it.** `POST /api/v1/access` with the
  token answers with a cookie that holds a random session identifier (`HttpOnly`,
  `SameSite=Strict`). Sessions live in the memory of the control plane, sixty-four at most, and
  end with it or after thirty days. The token itself is never stored in the browser.
  `GET /api/v1/access` says whether a token is required and whether this browser has a
  session; `DELETE /api/v1/access` ends the session. Those three are the only routes served
  without a session. A program uses the same routes and keeps the cookie.
- **Wrong tokens are counted.** Five from one address, or thirty from all addresses together,
  within ten minutes: the next ones are not even compared and get `too_many_attempts` with the
  time to wait. A session that already exists keeps working meanwhile, so a person who guesses
  cannot lock the owner out of a browser that is already in.
- **Writes sent by another site are refused**, gate on or off: a request that is not a plain
  read and whose `Origin` names another host than the one it was sent to gets `forbidden`.
- **Three error codes join the API**: `unauthorized`, `forbidden`, `too_many_attempts`.

## Consequences

- Opening the application to a network is two settings in one file, and forgetting the token
  stops the start instead of exposing the library.
- The interface, its fonts and its scripts are served without a session: they hold nothing
  private, and the screen that asks for the token needs them.
- Restarting the control plane ends every session: people type the token again.
- **The connection is not encrypted.** The token and the session travel in clear text over
  HTTP, which is acceptable on a home network one trusts and nowhere else. Reaching the
  application from the internet needs something that encrypts in front of it (a VPN such as
  WireGuard or Tailscale, or a reverse proxy with TLS); the documentation says so, and the
  cookie is marked `Secure` when the request came through such a proxy over HTTPS.
- Behind a proxy that hides addresses, every client counts as one address: five wrong tokens
  keep everyone who is not yet in waiting for up to ten minutes.

## Alternatives considered

- **A reverse proxy container, as in the prototype.** One more image and a second list of
  routes; the limit on tries and the origin check are forty lines of rules here.
- **A cookie derived from the token**, with nothing to remember. Every request would then be a
  try at the token that no limit may count without locking out stale browsers.
- **The token in an `Authorization` header for programs.** A second way in to limit and to
  explain; a program can keep a cookie.
- **Accounts and passwords.** Out of scope for a single-user tool; nothing here prevents them
  later.
