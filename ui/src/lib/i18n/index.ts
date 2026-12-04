import { en, type MessageKey, type Messages } from './en';
import { fr } from './fr';

export type { MessageKey } from './en';

export const LANGUAGES = ['en', 'fr'] as const;
export type Language = (typeof LANGUAGES)[number];

export const catalogues: Record<Language, Messages> = { en, fr };

export type Variables = Record<string, string | number>;

/** Looks a message up and replaces its `{name}` placeholders. An unknown placeholder stays as is. */
export function translate(messages: Messages, key: MessageKey, variables: Variables = {}): string {
  return messages[key].replace(/\{(\w+)\}/g, (placeholder, name: string) =>
    name in variables ? String(variables[name]) : placeholder
  );
}

function asLanguage(value: string | null | undefined): Language | null {
  const code = value?.toLowerCase().split('-')[0];
  return LANGUAGES.find((language) => language === code) ?? null;
}

/** The saved choice wins, then the browser's language, then English. */
export function detectLanguage(
  stored: string | null | undefined,
  browser: string | null | undefined
): Language {
  return asLanguage(stored) ?? asLanguage(browser) ?? 'en';
}
