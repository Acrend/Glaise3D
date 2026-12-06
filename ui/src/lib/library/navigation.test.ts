import { describe, expect, it } from 'vitest';
import { adjacentTile } from './navigation';

describe('library keyboard navigation', () => {
  it('moves by row in a grid, including a partial row after a date heading', () => {
    const tiles = [
      { x: 10, y: 0 },
      { x: 20, y: 0 },
      { x: 10, y: 35 }
    ];
    expect(adjacentTile(tiles, 0, 'ArrowRight')).toBe(1);
    expect(adjacentTile(tiles, 1, 'ArrowDown')).toBe(2);
    expect(adjacentTile(tiles, 1, 'ArrowRight')).toBe(1);
    expect(adjacentTile(tiles, 2, 'ArrowUp')).toBe(0);
  });

  it('moves down and up in a list', () => {
    const tiles = [
      { x: 10, y: 0 },
      { x: 10, y: 20 },
      { x: 10, y: 50 }
    ];
    expect(adjacentTile(tiles, 1, 'ArrowDown')).toBe(2);
    expect(adjacentTile(tiles, 2, 'ArrowUp')).toBe(1);
  });
});
