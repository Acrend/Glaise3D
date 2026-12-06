export type Direction = 'ArrowUp' | 'ArrowDown' | 'ArrowLeft' | 'ArrowRight';
export type TilePosition = { x: number; y: number };

export function isArrow(key: string): key is Direction {
  return ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(key);
}

/** Finds the closest tile in the next row or in the same row for horizontal movement. */
export function adjacentTile(tiles: readonly TilePosition[], index: number, direction: Direction) {
  const current = tiles[index];
  if (!current) return index;
  const vertical = direction === 'ArrowUp' || direction === 'ArrowDown';
  const sign = direction === 'ArrowDown' || direction === 'ArrowRight' ? 1 : -1;
  let best = index;
  let nearest = Infinity;
  let alignment = Infinity;
  tiles.forEach((tile, position) => {
    const dx = tile.x - current.x;
    const dy = tile.y - current.y;
    const distance = (vertical ? dy : dx) * sign;
    const sideways = Math.abs(vertical ? dx : dy);
    if (distance < 1 || (!vertical && sideways >= 1)) return;
    if (distance < nearest || (distance === nearest && sideways < alignment)) {
      best = position;
      nearest = distance;
      alignment = sideways;
    }
  });
  return best;
}
