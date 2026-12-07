---
title: Remote access
description: How to open Glaise3D to a phone or another computer of the same network, with one token, and why the connection must not leave a trusted network as it is.
sidebar:
  order: 4
---

By default Glaise3D listens on your own machine only: `compose.yaml` publishes the port on
`127.0.0.1`. To use the studio from a phone, or to put the GPU in another room, you open it to
the network on purpose, with a token.

The reasons for each rule below are in
[ADR 0027](../decisions/0027-one-token-opens-the-application-to-another-machine.md).

## Why a token

Glaise3D has no accounts. Anyone who reaches the application can start jobs, download models and
delete the library, so opening it must never be an accident.

## The two settings

Put them in the `.env` file beside `compose.yaml` (see [Installing](installing.md)).

| Setting | Default | What it does |
| --- | --- | --- |
| `GLAISE_BIND` | `127.0.0.1` | The address the application is published on. Anything that is not a loopback address makes it reachable from the network |
| `GLAISE_ACCESS_TOKEN` | none | The token that opens the application: sixteen characters at least. Without it, the gate is open |

Make a token with:

```sh
openssl rand -hex 24
```

## What the gate does

- **One token.** The control plane itself is the gate; there is no second container. The token is
  asked for once, by a screen of the interface.
- **A session per browser.** The token is checked once, then the browser keeps a cookie that
  holds a random session identifier (`HttpOnly`, `SameSite=Strict`). The token itself is never
  stored in the browser. Sessions live in the memory of the control plane: sixty-four at most,
  each ending after thirty days or when the control plane restarts, in which case you type the
  token again. When a session ends (you leave, it expires, or a sixty-fifth one pushes it out),
  the live updates that its tabs were receiving stop at once.
- **A limit on wrong tries.** Five wrong tokens from one address, or thirty from all addresses
  together, within ten minutes: the next ones are not even compared, and the answer says how
  long to wait. A browser that is already in keeps working meanwhile.
- **No other site can show the studio in a frame**, whether the gate is on or off, so no page can
  hide it under buttons of its own and make you click in it. The pages of the interface also load
  scripts only from the control plane (a `Content-Security-Policy`). Open the studio in a tab of
  its own rather than inside a dashboard.
- **No start without a token when reachable.** If `GLAISE_BIND` is not a loopback address and no
  token is set, the control plane refuses to start and says why. A token shorter than sixteen
  characters is refused too.
- **Writes sent by another site are refused**, whether the gate is on or off: a request that is
  not a plain read and whose origin names another host than the one it was sent to is refused.
- **Without a token, only the names of this machine are served.** A page of another site could
  otherwise point its own name at 127.0.0.1 (DNS rebinding) and use the API from your browser.
  So while the gate is open, the API answers only requests sent to `localhost`, `127.0.0.1` or
  `[::1]`, on any port, and refuses the others, reads included. To open the application under
  another name of this machine (a name from `/etc/hosts`, for example), add it to
  `GLAISE_ALLOWED_HOSTS`, comma-separated. `compose.yaml` adds `glaise`, the name of the service
  on the network of the stack, which the tests use. With a token this check is not needed: the
  browser sends the session only to the name it was given for. A reverse proxy in front of an
  application without a token must keep the browser's `Host`, or check the names itself (see
  [ADR 0041](../decisions/0041-without-a-token-only-the-names-of-this-machine-are-served.md)).

A program that uses the API uses the same routes and keeps the cookie.

## The connection is not encrypted

The token and the session travel in clear text over HTTP. That is acceptable on a home network
you trust, and nowhere else.

To reach the application from outside such a network, put something that encrypts in front of
it: a VPN such as WireGuard or Tailscale, or a reverse proxy with TLS. Behind a proxy that hides
addresses, every client counts as one address, so five wrong tokens keep everyone who is not yet
in waiting for up to ten minutes.
