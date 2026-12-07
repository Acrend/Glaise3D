---
title: "ADR 0003: English repository, bilingual interface"
description: Code, commits and documentation are in English; the interface ships in English and French.
sidebar:
  label: "0003 English and French"
---

**Status:** Accepted · amended by
[0048](0048-more-interface-languages-english-and-french-kept-complete.md) · **Date:** 2026-12-04

## Context

The prototype is in French throughout: interface, comments, task names, variable names, commit
messages. The maintainers are French speakers. The project is public, aims at packages for three
operating systems, and will be worked on by coding agents and, hopefully, outside contributors.

## Decision

- **English** for everything committed: code, identifiers, comments, commit messages, issues,
  pull requests, documentation.
- **The interface is bilingual**, English and French, from the first screen. Every visible string
  goes through a message catalogue; none is hard-coded in a component.
- **French documentation** is limited to the front page (`README.fr.md`) and the introductory
  pages of this site under `/fr/`. Untranslated pages fall back to English.

## Consequences

- Porting a prototype module includes translating its identifiers and comments.
- The French wording of the prototype's interface is kept as the French catalogue: it was written
  with care and tested by use.
- French domain terms are given once in the documentation where they help, for example
  pieces (« pièces »).

## Alternatives considered

- **English code, French documentation and interface first.** Rejected: the documentation is what
  newcomers and agents read first.
- **Everything in French.** Rejected: it closes the project to most potential contributors.
