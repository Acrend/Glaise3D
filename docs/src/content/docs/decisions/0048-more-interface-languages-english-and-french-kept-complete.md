---
title: "ADR 0048: More interface languages, English and French kept complete"
description: The interface also ships in German, Spanish, Italian, Russian, Arabic, Chinese and Japanese; only English and French are written with every change, and a language that lags too far is marked partial.
sidebar:
  label: "0048 More languages"
---

**Status:** Accepted · **Date:** 2026-12-07

Amends [ADR 0003](0003-english-repository-bilingual-interface.md): the repository stays in
English and English and French stay the two languages of development; the interface gains seven
more languages.

## Context

ADR 0003 made the interface bilingual, and a test required every catalogue to hold every message.
The maintainers want the studio usable in German, Spanish, Italian, Russian, Arabic, Chinese and
Japanese. Nobody on the project reads all of them, so they cannot be kept in step with each
change the way French is: holding them to the same test would block every pull request that adds
a sentence until seven translations are found.

## Decision

- **Development is in English and French.** A change that adds or rewrites a message writes it in
  `en.ts` and `fr.ts`, as before. The French catalogue is typed as a complete `Messages`: a
  missing French message fails the type check.
- **The other languages are translated in passes.** Their catalogues (`de`, `es`, `it`, `ru`,
  `ar`, `zh`, `ja`) are typed as a `Translation`, which may lack messages but not invent keys. A
  pass brings a language back in line with English, all at once.
- **A missing message is shown in English.** Every catalogue is completed with the English one
  when the interface loads, so a lagging language never shows a key or an empty label.
- **A lagging language is marked partial.** When a language translates less than 95 % of the
  English messages (`PARTIAL_BELOW` in `ui/src/lib/i18n/index.ts`), the language menu shows a
  "partial" tag beside it, with the share translated in its tooltip.
- **Arabic is written right to left.** The page takes `dir="rtl"` when Arabic is chosen.
- **A flag beside each language name**, in the menu and on its button, so that someone who
  switched to a language they cannot read finds the menu again. A flag is a landmark, not a claim
  that a language belongs to one country: English takes the British flag and Arabic the flag of
  the Arab League. The flags come from `flag-icons` (MIT); only the nine used are bundled.
- **A placeholder means the same everywhere.** A test checks that every translated message keeps
  the placeholders of its English text.
- Simplified Chinese stands for Chinese: a browser set to any `zh-*` gets it.

## Consequences

- Pull requests keep the same rule as before (English and French), and no longer need anyone who
  reads the other languages.
- Between passes, users of the other languages see some English. The tag tells them so instead
  of letting them wonder.
- The first pass was translated by language models and has not yet been read by native speakers;
  corrections are welcome as ordinary pull requests.
- The interface's CSS was written for left-to-right text. In Arabic the browser mirrors the flow
  of text and of flex rows, but positions written with `left` and `right` stay where they are.
- The fonts bundled with the interface cover Latin and Cyrillic; Arabic, Chinese and Japanese are
  drawn with the system's fonts.

## Alternatives considered

- **Every language complete in every pull request.** Rejected: it would stop work for want of a
  translator.
- **Languages loaded from outside the build (community files).** Rejected for now: a catalogue in
  the repository is checked by the type checker and the tests, and a missing key cannot break the
  interface.
- **Hiding a language until it is complete.** Rejected: a language at 90 % is more useful than none,
  as long as it says so.
