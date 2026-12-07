import { describe, expect, it } from 'vitest';
import {
  catalogues,
  coverage,
  detectLanguage,
  direction,
  LANGUAGES,
  translate,
  translationOf
} from './index';
import { en } from './en';

describe('translate', () => {
  it('returns the message of the catalogue', () => {
    expect(translate(en, 'cancel')).toBe('Cancel');
    expect(translate(catalogues.fr, 'cancel')).toBe('Annuler');
  });

  it('fills in placeholders, numbers included', () => {
    expect(translate(en, 'stepCounter', { step: 3, total: 20 })).toBe('Step 3 of 20');
  });

  it('leaves a placeholder without a value untouched', () => {
    expect(translate(en, 'stepCounter', { step: 3 })).toBe('Step 3 of {total}');
  });
});

describe('catalogues', () => {
  const placeholders = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort().join();
  const keys = Object.keys(en) as (keyof typeof en)[];

  it('hold every message in every language, English filling the gaps', () => {
    for (const code of LANGUAGES) {
      expect(Object.keys(catalogues[code]).sort(), code).toEqual([...keys].sort());
    }
  });

  it('keep English and French complete', () => {
    expect(coverage.en).toBe(1);
    expect(coverage.fr).toBe(1);
  });

  it('translate only known messages, with the placeholders of the English text', () => {
    for (const code of LANGUAGES) {
      for (const [key, text] of Object.entries(translationOf(code))) {
        expect(keys, `${code}.${key}`).toContain(key);
        expect(placeholders(text ?? ''), `${code}.${key}`).toBe(
          placeholders(en[key as keyof typeof en])
        );
      }
    }
  });

  it('give each language its own name', () => {
    const names = LANGUAGES.map((code) => catalogues[code].languageName);
    expect(new Set(names).size).toBe(LANGUAGES.length);
  });
});

describe('direction', () => {
  it('writes Arabic from right to left and the others from left to right', () => {
    expect(direction('ar')).toBe('rtl');
    expect(direction('en')).toBe('ltr');
    expect(direction('ja')).toBe('ltr');
  });
});

describe('detectLanguage', () => {
  it('prefers the saved choice', () => {
    expect(detectLanguage('fr', 'en-US')).toBe('fr');
  });

  it('falls back to the browser language, regional variants included', () => {
    expect(detectLanguage(null, 'fr-CA')).toBe('fr');
    expect(detectLanguage(null, 'zh-CN')).toBe('zh');
    expect(detectLanguage(null, 'pt-BR')).toBe('en');
  });

  it('ignores unsupported values and ends on English', () => {
    expect(detectLanguage('invalid_language', 'invalid_language')).toBe('en');
    expect(detectLanguage(undefined, undefined)).toBe('en');
  });
});
