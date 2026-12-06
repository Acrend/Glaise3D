import {
  catalogues,
  detectLanguage,
  translate,
  type Language,
  type MessageKey,
  type Variables
} from '../i18n';

const STORAGE_KEY = 'glaise3d.language';

function readStored(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null; // storage can be blocked by the browser settings
  }
}

let current = $state<Language>(detectLanguage(readStored(), navigator.language));

export const language = {
  get current(): Language {
    return current;
  },
  set(next: Language) {
    current = next;
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // The choice still applies until the page is closed.
    }
  }
};

/** Translates a message into the current language. Reactive: reading it inside markup tracks the language. */
export function t(key: MessageKey, variables?: Variables): string {
  return translate(catalogues[current], key, variables);
}
