import { describe, expect, it } from 'vitest';
import { catalogues, detectLanguage, translate } from './index';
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
  it('use the same keys and placeholders in every language', () => {
    const placeholders = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort().join();
    const keys = Object.keys(en) as (keyof typeof en)[];
    for (const [code, messages] of Object.entries(catalogues)) {
      expect(Object.keys(messages).sort(), code).toEqual([...keys].sort());
      for (const key of keys) {
        expect(placeholders(messages[key]), `${code}.${key}`).toBe(placeholders(en[key]));
      }
    }
  });
});

describe('detectLanguage', () => {
  it('prefers the saved choice', () => {
    expect(detectLanguage('fr', 'en-US')).toBe('fr');
  });

  it('falls back to the browser language, regional variants included', () => {
    expect(detectLanguage(null, 'fr-CA')).toBe('fr');
  });

  it('ignores unsupported values and ends on English', () => {
    expect(detectLanguage('invalid_language', 'invalid_language')).toBe('en');
    expect(detectLanguage(undefined, undefined)).toBe('en');
  });
});
