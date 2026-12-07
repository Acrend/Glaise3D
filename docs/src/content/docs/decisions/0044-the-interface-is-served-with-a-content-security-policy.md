---
title: "ADR 0044: The interface is served with a Content-Security-Policy"
description: Every answer of the control plane forbids framing and sniffing; the interface loads only what it serves itself, with its one inline script allowed by hash.
sidebar:
  label: "0044 Content-Security-Policy"
---

**Status:** Accepted · **Date:** 2026-12-07

Completes [ADR 0027](0027-one-token-opens-the-application-to-another-machine.md) (the access gate) and
[ADR 0007](0007-web-interface-stack.md) (the interface stack).

## Context

The control plane served the interface with no `Content-Security-Policy`, `X-Frame-Options` or
`X-Content-Type-Options`; only job files had a policy (`sandbox`). With the gate open, the
default on this machine, any site could load the studio in an invisible frame and make the user
click in it: agree to a licence, start downloads of tens of GB, delete models or creations. The
check of `Origin` on writes does not help, since the framed page is the studio itself. The
security review of 7 December 2026 found it.

## Decision

- **Every answer carries the same headers**, set by the control plane on the whole router:
  `Content-Security-Policy` with `frame-ancestors 'none'`, `X-Frame-Options: DENY` (the same rule
  for older browsers), `X-Content-Type-Options: nosniff` and `Referrer-Policy: same-origin`.
- **The interface loads only what the control plane serves**: `default-src 'self'`, plus `blob:`
  and `data:` for pictures and fetches (the viewer reads the textures of a model through them)
  and `data:` for fonts. Styles keep `'unsafe-inline'`, since Svelte writes `style` attributes.
  `object-src 'none'`, `base-uri 'none'` and `form-action 'self'` close the rest.
- **Scripts are narrowed by the build.** The header allows inline scripts, because the start-up
  script of SvelteKit changes with every build and the control plane does not know it. The build
  (SvelteKit's `csp` option in `hash` mode) writes a `<meta>` policy at the top of `index.html`
  that allows only the hash of that script, and the browser enforces both policies. No other
  inline script is written: the theme script is a file of its own.
- **Job files keep their own stricter policy** (`sandbox`, no scripts), with
  `frame-ancestors 'none'` too.
- **Not `Referrer-Policy: no-referrer`**: under it a browser sends `Origin: null` with a write to
  the same site, which the control plane refuses as sent by another site.

## Consequences

- The studio cannot be embedded in a dashboard or another page; it opens in a tab of its own.
- A new kind of resource (a web worker, WebAssembly, a font or a picture from another host)
  needs the policy changed in `crates/glaise-server/src/api.rs` first. The Playwright tests fail
  on any refusal of the policy, so such a change is noticed.
- An inline script added to `ui/src/app.html` would be refused: it goes in `ui/static/`.

## Alternatives considered

- **The policy only in the `<meta>` tag.** A meta policy cannot carry `frame-ancestors`, and the
  API answers would carry none.
- **The control plane computing the hashes of `index.html` at start.** Strict without the build's
  help, but the server would parse HTML for what SvelteKit already does.
- **Only `frame-ancestors` and `X-Frame-Options`.** Enough for the framing, but it leaves the
  rest of the page unprotected against an injected script.
