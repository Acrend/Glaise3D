import { describe, expect, it } from 'vitest';
import { designFor, readDesign, suggest } from './pattern';
import { DEFAULT_SETTINGS, garmentParams, settingsFrom } from './cloth';

describe('portable garment patterns', () => {
  it('proposes a multi-region coat and keeps its cut in a recut', () => {
    const { design, length, fullness } = suggest(
      'Manteau ouvert à capuche, mi-mollet, manches larges',
      'head'
    );
    expect(design).toMatchObject({ base: 'coat', hood: true, open: true });
    expect(length).toBeGreaterThan(80);
    expect(fullness).toBeGreaterThan(50);
    const settings = { ...DEFAULT_SETTINGS, pattern: JSON.stringify(design) };
    expect(settingsFrom(garmentParams('head', settings))).toEqual(settings);
  });
  it('distinguishes short sleeves from shorts', () => {
    expect(suggest('short-sleeved shirt', 'lower').design.base).toBe('shirt');
    expect(suggest('shorts', 'upper').design.base).toBe('pants');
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
