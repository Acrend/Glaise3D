---
title: "ADR 0013: Documentation with Astro Starlight on GitHub Pages"
description: The documentation is plain Markdown in the repository, built with Astro Starlight and deployed to GitHub Pages by CI.
sidebar:
  label: "0013 Documentation site"
---

**Status:** Accepted · **Date:** 2026-12-04

## Context

The documentation must be bilingual, live next to the code, read well both on the site and when
browsed on GitHub, support diagrams, and build inside a container. Package registry data on
4 December 2026:

| Generator | Latest stable | Activity over twelve months |
| --- | --- | --- |
| VitePress | 1.6.4, with 2.0 in alpha since 2025 | No stable release; its Mermaid plugin last released in September 2024 |
| Astro Starlight | 0.43.2 on Astro 7.4 | 45 stable releases of Starlight, 112 of Astro |

## Decision

- **Astro Starlight**, in `docs/`, with content under `docs/src/content/docs/`.
- English at the root, French under `/fr/`. A page without a translation falls back to English.
- Markdown stays GitHub-friendly: links between pages are relative paths to `.md` files, callouts
  use GitHub's alert syntax, diagrams are Mermaid blocks. Plugins convert them at build time.
- Links are converted by a small plugin kept in this repository (`docs/src/plugins/`), which also
  stops the build when a link points to a file that does not exist.
- CI builds the site on every pull request and deploys `main` to GitHub Pages.
- Browser tests open every page, follow every internal link and take screenshots.

## Landing page

The English and French home pages live in `docs/src/pages/index.astro` and
`docs/src/pages/fr/index.astro`. They share the standalone layout, section components, styles
and scripts in `docs/src/landing/`. Update the copy in both dictionaries in `landing/text/`.
Every hardware or performance figure on the landing must come from the
[hardware guide](../guide/hardware.md), which records the scope of the measurements.

## Consequences

- The content sits four directories deep, the price of Starlight's conventions.
- Astro 7 replaced its Markdown engine, and third-party link plugins written for the previous one
  no longer apply. Owning sixty lines of plugin is cheaper than waiting for them.
- Starlight is still at version 0.x. Versions are pinned and updated through Dependabot, and the
  browser tests catch a broken upgrade.
- The same toolchain (Astro, Vite) can later host interactive examples, such as a model viewer.

## Alternatives considered

- **VitePress.** Content in a flat `docs/` folder and a simpler setup, but the stable line is
  stalled.
- **mdBook.** Fits a Rust project, but has weak support for translations and landing pages.
- **The README and a wiki.** No review, no versioning with the code, no translation structure.
