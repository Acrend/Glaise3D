import { describe, expect, it } from 'vitest';
import { clampToGrid, shownValue, typedValue } from './slider-field';

// The memory panel: megabytes shown as gigabytes, with arrows of half a gigabyte.
const vram = { min: 0, max: 32768, scale: 1024, grid: 512 };

describe('shownValue', () => {
  it('shows a value off the grid on the grid', () => {
    expect(shownValue(24244, vram)).toBe('23.5');
    expect(shownValue(24576, vram)).toBe('24');
  });
});

describe('clampToGrid', () => {
  it('snaps and keeps the value inside the bounds', () => {
    expect(clampToGrid(24300, vram)).toBe(24064);
    expect(clampToGrid(40000, vram)).toBe(32768);
    expect(clampToGrid(-5, vram)).toBe(0);
  });
});

describe('typedValue', () => {
  it('saves nothing when the field only lost focus', () => {
    // A detected budget of 24244 MB shows as 23.5: tabbing through must not save 24064.
    expect(typedValue(shownValue(24244, vram), false, vram)).toBeUndefined();
  });

  it('saves the figure the user typed, on the grid', () => {
    expect(typedValue('20', true, vram)).toBe(20480);
    expect(typedValue(20.3, true, vram)).toBe(20992);
  });

  it('saves nothing for an emptied or unreadable field', () => {
    expect(typedValue('', true, vram)).toBeUndefined();
    expect(typedValue(null, true, vram)).toBeUndefined();
  });
});
