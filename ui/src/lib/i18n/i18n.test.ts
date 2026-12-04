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
  it('use the same placeholders in both languages', () => {
    const placeholders = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort().join();
    for (const key of Object.keys(en) as (keyof typeof en)[]) {
      expect(placeholders(catalogues.fr[key]), key).toBe(placeholders(en[key]));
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
    expect(detectLanguage('de', 'es-ES')).toBe('en');
    expect(detectLanguage(undefined, undefined)).toBe('en');
  });
});
