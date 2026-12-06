import { describe, expect, it } from 'vitest';
import { MARK_LAYERS, markColours, markSvg, tabIconHref } from './brand';

describe('the mark', () => {
  it('has three layers, each coloured from the accent', () => {
    expect(MARK_LAYERS).toHaveLength(3);
    const colours = markColours('#3366ff');
    expect(colours).toHaveLength(3);
    for (const colour of colours) expect(colour).toContain('#3366ff');
    expect(new Set(colours).size).toBe(3);
  });

  it('is a standalone SVG document with one path per layer', () => {
    const svg = markSvg('#3366ff');
    expect(svg.startsWith('<svg xmlns="http://www.w3.org/2000/svg"')).toBe(true);
    expect(svg.match(/<path /g)).toHaveLength(3);
  });

  it('gives the icon of the tab as a data URL that carries the accent', () => {
    const href = tabIconHref('#3366ff');
    expect(href.startsWith('data:image/svg+xml,')).toBe(true);
    expect(decodeURIComponent(href)).toContain('#3366ff');
  });
});
