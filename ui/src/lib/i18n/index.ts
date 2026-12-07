import { en, type MessageKey, type Messages } from './en';

export type { MessageKey } from './en';

/**
 * A catalogue of a language that may lag behind English (ADR 0048). It names its language and
 * translates what it can; a message it lacks is shown in English.
 */
export type Translation = Partial<Messages> & Pick<Messages, 'languageName'>;

const files = import.meta.glob<Translation>(['./*.ts', '!./en.ts', '!./index.ts', '!./*.test.ts'], {
  eager: true,
  import: 'default'
});

function file(code: string): Translation {
  const messages = files[`./${code}.ts`];
  if (!messages) throw new Error(`A catalogue is required for ${code}`);
  return messages;
}

// English and French are written with every change, so the French file is typed as a complete
// `Messages` (see fr.ts): a missing key fails the type check there. The other languages are
// translated in passes and may miss messages. Add one entry for each catalogue; the order is the
// order of the language menu.
const translations = {
  en: en as Translation,
  fr: file('fr'),
  de: file('de'),
  es: file('es'),
  it: file('it'),
  ru: file('ru'),
  ar: file('ar'),
  zh: file('zh'),
  ja: file('ja')
};

export type Language = keyof typeof translations;
export const LANGUAGES = Object.keys(translations) as Language[];

const KEYS = Object.keys(en) as MessageKey[];

/** Every catalogue, completed with English where a translation is missing. */
export const catalogues = Object.fromEntries(
  LANGUAGES.map((code) => [code, { ...en, ...translations[code] }])
) as Record<Language, Messages>;

/** The share of the English messages a language translates, from 0 to 1. */
export const coverage = Object.fromEntries(
  LANGUAGES.map((code) => [
    code,
    KEYS.filter((key) => key in translations[code]).length / KEYS.length
  ])
) as Record<Language, number>;

/** Below this share of translated messages, the language menu marks a language as partial. */
export const PARTIAL_BELOW = 0.95;

export function isPartial(code: Language): boolean {
  return coverage[code] < PARTIAL_BELOW;
}

/** The messages a catalogue holds itself, without the English ones it falls back on. */
export function translationOf(code: Language): Translation {
  return translations[code];
}

const RIGHT_TO_LEFT: ReadonlySet<Language> = new Set(['ar']);

/** The writing direction of a language, for the `dir` attribute of the page. */
export function direction(code: Language): 'ltr' | 'rtl' {
  return RIGHT_TO_LEFT.has(code) ? 'rtl' : 'ltr';
}

export type Variables = Record<string, string | number>;

/** Looks a message up and replaces its `{name}` placeholders. An unknown placeholder stays as is. */
export function translate(messages: Messages, key: MessageKey, variables: Variables = {}): string {
  return messages[key].replace(/\{(\w+)\}/g, (placeholder, name: string) =>
    name in variables ? String(variables[name]) : placeholder
  );
}

function asLanguage(value: string | null | undefined): Language | null {
  const code = value?.toLowerCase();
  return (
    LANGUAGES.find((language) => language.toLowerCase() === code) ??
    LANGUAGES.find((language) => language === code?.split('-')[0]) ??
    null
  );
}

/** The saved choice wins, then the browser's language, then English. */
export function detectLanguage(
  stored: string | null | undefined,
  browser: string | null | undefined
): Language {
  return asLanguage(stored) ?? asLanguage(browser) ?? 'en';
}
