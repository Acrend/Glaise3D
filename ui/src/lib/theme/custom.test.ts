import { describe, expect, it } from 'vitest';
import {
  contrast,
  DEFAULT_CUSTOM,
  deriveTokens,
  exportPalette,
  importPalette,
  mix,
  nudge
} from './custom';

describe('colour helpers', () => {
  it('mixes by share of the second colour', () => {
    expect(mix('#000000', '#ffffff', 0)).toBe('#000000');
    expect(mix('#000000', '#ffffff', 1)).toBe('#ffffff');
    expect(mix('#000000', '#ffffff', 0.5)).toBe('#808080');
  });

  it('measures the WCAG contrast', () => {
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21, 0);
    expect(contrast('#777777', '#777777')).toBeCloseTo(1, 5);
  });

  it('leaves a readable colour alone and nudges a weak one to the minimum', () => {
    expect(nudge('#ffffff', '#000000')).toBe('#ffffff');
    const weak = nudge('#444444', '#222222');
    expect(weak).not.toBe('#444444');
    expect(contrast(weak, '#222222')).toBeGreaterThanOrEqual(4.5);
    const onLight = nudge('#bbbbbb', '#ffffff');
    expect(contrast(onLight, '#ffffff')).toBeGreaterThanOrEqual(4.5);
  });
});

function tokenMap(palette: Parameters<typeof deriveTokens>[0]) {
  const map = new Map(Object.entries(deriveTokens(palette)));
  return { get: (name: string) => map.get(name) ?? '', has: (name: string) => map.has(name) };
}

describe('deriveTokens', () => {
  const required = [
    '--bg',
    '--surface',
    '--surface-2',
    '--surface-3',
    '--line',
    '--line-strong',
    '--text',
    '--muted',
    '--faint',
    '--accent',
    '--accent-hover',
    '--accent-ink',
    '--accent-soft',
    '--info',
    '--ok',
    '--danger',
    '--c-image',
    '--c-rig',
    '--stage-a',
    '--stage-b',
    '--grid',
    '--wire',
    '--clay',
    '--shadow'
  ];

  it('defines every token', () => {
    const tokens = tokenMap(DEFAULT_CUSTOM);
    for (const name of required) expect(tokens.get(name), name).toBeTruthy();
  });

  it('guards text, muted text and accent against a weak input', () => {
    const tokens = tokenMap({
      base: 'dark',
      bg: '#202020',
      surface: '#282828',
      text: '#303030',
      accent: '#242424',
      info: '#262626'
    });
    expect(contrast(tokens.get('--text'), tokens.get('--surface'))).toBeGreaterThanOrEqual(4.5);
    expect(contrast(tokens.get('--muted'), tokens.get('--surface'))).toBeGreaterThanOrEqual(4.5);
    expect(contrast(tokens.get('--accent'), tokens.get('--bg'))).toBeGreaterThanOrEqual(3);
  });

  it('keeps a readable ink on the accent in a light base', () => {
    const tokens = tokenMap({
      base: 'light',
      bg: '#f0f0f0',
      surface: '#ffffff',
      text: '#111111',
      accent: '#2348d8',
      info: '#0f7fa8'
    });
    expect(contrast(tokens.get('--accent-ink'), tokens.get('--accent'))).toBeGreaterThanOrEqual(
      4.5
    );
  });
});

describe('sharing', () => {
  it('round-trips a palette', () => {
    expect(importPalette(exportPalette(DEFAULT_CUSTOM))).toEqual(DEFAULT_CUSTOM);
  });

  it('refuses text that is not a complete palette', () => {
    expect(importPalette('nope')).toBeNull();
    expect(importPalette('{"base":"dark"}')).toBeNull();
    expect(importPalette(JSON.stringify({ ...DEFAULT_CUSTOM, bg: 'red' }))).toBeNull();
    expect(importPalette(JSON.stringify({ ...DEFAULT_CUSTOM, base: 'grey' }))).toBeNull();
  });
});
