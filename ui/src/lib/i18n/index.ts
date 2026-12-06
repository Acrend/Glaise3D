import { en, type MessageKey, type Messages } from './en';

export type { MessageKey } from './en';

const files = import.meta.glob<Messages>(['./*.ts', '!./en.ts', '!./index.ts', '!./*.test.ts'], {
  eager: true,
  import: 'default'
});

function catalogue(code: string): Messages {
  const messages = files[`./${code}.ts`];
  if (!messages) throw new Error(`A catalogue is required for ${code}`);
  return messages;
}

// Add one entry for each catalogue. The catalogue supplies the language's name in its own language.
export const catalogues = {
  en,
  fr: catalogue('fr')
};

export type Language = keyof typeof catalogues;
export const LANGUAGES = Object.keys(catalogues) as Language[];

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
