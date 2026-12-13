import { en } from '../i18n/en';
import fr from '../i18n/fr';
import { describe, expect, it } from 'vitest';
import {
  applyPreset,
  presets,
  basesFor,
  compatiblePattern,
  designFor,
  patternZones,
  readDesign,
  suggest
} from './pattern';
import { DEFAULT_SETTINGS, garmentParams, settingsFrom } from './cloth';

describe('portable garment patterns', () => {
  it('proposes a multi-region coat and keeps its cut in a recut', () => {
    const { design, length, fullness } = suggest(
      'Manteau ouvert à capuche, mi-mollet, manches larges',
      'upper'
    );
    expect(design).toMatchObject({ base: 'coat', hood: true, open: true });
    expect(length).toBeGreaterThan(80);
    expect(fullness).toBeGreaterThan(50);
    const settings = { ...DEFAULT_SETTINGS, pattern: JSON.stringify(design) };
    expect(settingsFrom(garmentParams('upper', settings))).toEqual(settings);
  });
  it('distinguishes short sleeves from shorts', () => {
    expect(suggest('short-sleeved shirt', 'lower').design.base).toBe('shirt');
    expect(suggest('shorts', 'upper').design.base).toBe('pants');
  });
  it('routes a hat to the head and coats to the upper body, with distinct coverage', () => {
    expect(basesFor('lower')).not.toContain('hat');
    expect(basesFor('head')).toContain('hat');
    expect(suggest('chapeau de feutre', 'lower')).toMatchObject({
      slot: 'head',
      design: { base: 'hat' }
    });
    expect(compatiblePattern('lower', designFor('hat'))).toBe(false);
    expect(patternZones('upper', { ...designFor('coat'), hood: true })).toEqual([
      'upper',
      'lower',
      'head'
    ]);
  });
  it('imports coordinates and rejects an unknown version', () => {
    const d = designFor('custom');
    d.panels.push({
      points: [
        [0.2, 0.7],
        [0.4, 0.7],
        [0.3, 0.5]
      ],
      pins: [0, 1],
      rigid: false
    });
    expect(readDesign(JSON.stringify(d))).toEqual(d);
    expect(() => readDesign(JSON.stringify({ ...d, version: 3 }))).toThrow();
  });
});

it('separates short cuts from shorts and sleeve length', () => {
  expect(suggest('jupe courte en jean', 'upper')).toMatchObject({
    slot: 'lower',
    design: { base: 'lower' },
    length: 18
  });
  expect(suggest('short cape', 'upper')).toMatchObject({ slot: 'back', length: 18 });
  expect(suggest('short en lin', 'upper').design.base).toBe('pants');
  expect(suggest('jupe courte', 'upper')).toMatchObject({ slot: 'lower', length: 18 });
  expect(suggest('robe à manches courtes', 'upper')).toMatchObject({
    length: 50,
    design: { sleeve: 0.28 }
  });
  expect(suggest('veste sans capuche', 'upper').design.hood).toBe(false);
});

describe('ready-made cuts', () => {
  it('keeps every preset portable and in its own slot', () => {
    const cuts = presets.map(applyPreset);
    expect(new Set(cuts.map((cut) => JSON.stringify(cut))).size).toBe(cuts.length);
    for (const { slot, design, ...shape } of cuts) {
      expect(compatiblePattern(slot, readDesign(JSON.stringify(design)))).toBe(true);
      const settings = { ...DEFAULT_SETTINGS, ...shape, pattern: JSON.stringify(design) };
      expect(settingsFrom(garmentParams(slot, settings))).toEqual(settings);
    }
  });
  it('applies shape settings from both languages', () => {
    expect(suggest('bustier', 'head')).toMatchObject({ slot: 'upper', straps: false });
    expect(suggest('haut à bretelles', 'upper')).toMatchObject({ straps: true, length: 75 });
    expect(suggest('hooded cloak', 'upper')).toMatchObject({
      slot: 'back',
      design: { hood: true }
    });
    expect(suggest('débardeur', 'lower')).toMatchObject({ design: { base: 'shirt', sleeve: 0 } });
    expect(suggest('bermuda shorts', 'upper')).toMatchObject({ length: 40, slot: 'lower' });
    expect(suggest('jupe bleue plissée', 'head').pleats).toBe(12);
    expect(suggest('straight skirt', 'lower').pleats).toBe(0);
    expect(suggest('polo à manches longues', 'head').design).toMatchObject({
      collar: true,
      sleeve: 0.96
    });
  });
});

it('recognizes the new bilingual pattern names and keeps the original T-shirt', () => {
  expect(presets.length).toBeGreaterThanOrEqual(51);
  expect(suggest('T-shirt', 'head').design.sleeve).toBe(0.28);
  for (const item of presets.slice(0, 30)) {
    for (const catalogue of [en, fr]) {
      const label = catalogue[`cutPreset_${item.key}`];
      expect(suggest(label, 'head'), label).toEqual(applyPreset(item));
    }
  }
  expect(() => readDesign('{"version":1,"base":"shirt","neckline":"unknown"}')).toThrow();
});
