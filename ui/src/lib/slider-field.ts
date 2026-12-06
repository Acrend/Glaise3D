// The arithmetic behind `SliderField`: a slider and an exact number field bound to one value.
// Everything the user sees or types sits on the grid of the arrows (`grid` raw units), so a
// figure from the server never shows as 23.17.

export interface FieldGrid {
  min: number;
  max: number;
  /** How many raw units make one displayed unit (1024 shows megabytes as gigabytes). */
  scale: number;
  /** The step of the arrows and of the slider, in raw units. */
  grid: number;
}

const snap = (raw: number, grid: number) => Math.round(raw / grid) * grid;

/** The text the exact field shows for a raw value: snapped to the grid, in displayed units. */
export function shownValue(raw: number, { grid, scale }: FieldGrid): string {
  return String(Math.round((snap(raw, grid) / scale) * 100) / 100);
}

/** A raw value moved onto the grid and inside the bounds. */
export function clampToGrid(raw: number, { min, max, grid }: FieldGrid): number {
  return Math.min(max, Math.max(min, Math.round(snap(raw, grid))));
}

/**
 * The raw value to save when the exact field is left or Enter is pressed, or `undefined` when
 * there is nothing to save. The field shows a snapped copy of the value, so leaving it untouched
 * is not a decision: saving that copy would move a value that is off the grid (a detected
 * memory budget of 23.67 GiB would become 23.5). Only a figure the user typed counts.
 */
export function typedValue(
  text: string | number | null,
  typed: boolean,
  field: FieldGrid
): number | undefined {
  if (!typed) return undefined;
  const parsed = Number.parseFloat(String(text));
  return Number.isNaN(parsed) ? undefined : clampToGrid(parsed * field.scale, field);
}
