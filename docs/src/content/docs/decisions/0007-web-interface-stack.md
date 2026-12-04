---
title: "ADR 0007: Web interface stack"
description: Proposed stack for the interface - Svelte 5 with SvelteKit as a static application, TypeScript, and the three.js viewer kept as plain modules.
sidebar:
  label: "0007 Interface stack"
---

**Status:** Proposed, open to debate · **Date:** 2026-12-04

## Context

The prototype's interface is plain HTML, CSS and JavaScript with no build step: a 719-line page, a
2,351-line script and 1,697 lines of CSS. It is fast and has no toolchain, but it has no
components, no types and no unit tests, and its text is hard-coded in French.

The maintainers want a modern, fast and efficient framework. The application is one page full of
panels around a three.js viewer. It needs no server rendering: the gateway serves static files,
and a desktop shell may embed them later. Much of the code will be written by agents and must
stay readable by humans.

## Decision

- **Svelte 5 with SvelteKit and its static adapter**, in TypeScript, built by Vite. The output is
  a folder of static files.
- **The three.js viewer and assembly editor stay plain TypeScript modules**, ported from the
  prototype and wrapped in thin components. They do not depend on the framework.
- **Typed message catalogues** for English and French
  ([ADR 0003](0003-english-repository-bilingual-interface.md)).
- **API calls go through the generated client** ([ADR 0006](0006-typed-worker-protocol.md)).
- Unit tests with Vitest; end-to-end tests with Playwright against mock workers.

Why Svelte: components compile to direct DOM updates with a small runtime, and a component reads
top to bottom as markup, style and script in one file. That is close to how the prototype is
written, which keeps the port of its CSS and markup mechanical. As of December 2026 the stack is
current and active (Svelte 5.60, SvelteKit 3.5, Vite 8).

## Consequences

- The interface gains a build step and a `node_modules` directory, both confined to containers.
- Components can be tested alone, and screens can be developed against the mock workers.
- The framework choice is contained: the viewer, the API client and the message catalogues do not
  depend on it.

## Alternatives considered

| Option | For | Against |
| --- | --- | --- |
| React 19 | Largest ecosystem, the most mature three.js binding, the framework agents write most fluently | Heavier runtime, more indirection for a panel-heavy screen |
| SolidJS 2 | Fine-grained reactivity, very fast | Smaller ecosystem; version 2.0 is recent |
| Vue 3 | Mature, approachable | Its compiled mode was still in beta in December 2026 |
| Rust to WebAssembly (Leptos, Dioxus) | One language front and back | The viewer is three.js; driving it through bindings would cost more than it saves |
| No framework, ES modules with JSDoc types | Cheapest port, no toolchain | No component model; the 2,351-line script problem returns |

If the maintainers weigh ecosystem size and agent fluency above run-time cost, React is the
alternative to pick. This record should be settled before the interface shell of version 0.1.0.
