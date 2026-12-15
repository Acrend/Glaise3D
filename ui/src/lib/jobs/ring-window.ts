// Moving, resizing and turning the window of a ring by hand, on the drawing it is read from.
// A window is an ellipse in pixels of a 1024 px view: y goes down, and a positive tilt turns it
// clockwise, as the worker reads it. Pure functions: the editor draws and follows the pointer.
import type { RingWindow } from './topology';

export const VIEW_SIDE = 1024;
/** What the worker accepts for a half-axis, a little inside: a window of one pixel means nothing. */
export const AXIS_RANGE = [3, 400] as const;

export type Point = [number, number];
/** What is dragged: the whole window, the end of one of its axes, or the handle that turns it. */
export type Grip = 'move' | 'width' | 'height' | 'turn';

const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));
const tenth = (value: number) => Math.round(value * 10) / 10;

/** A turn between -90 and 90 degrees: an ellipse turned by half a circle is itself. */
export function halfTurn(degrees: number): number {
  const turned = ((((degrees + 90) % 180) + 180) % 180) - 90;
  return tenth(turned);
}

/** The window held inside what the worker accepts, to a tenth of a pixel. */
export function settled(ring: RingWindow): RingWindow {
  return {
    ...ring,
    centre: [
      tenth(clamp(ring.centre[0], 0, VIEW_SIDE)),
      tenth(clamp(ring.centre[1], 0, VIEW_SIDE))
    ],
    axes: [tenth(clamp(ring.axes[0], ...AXIS_RANGE)), tenth(clamp(ring.axes[1], ...AXIS_RANGE))],
    tilt: halfTurn(ring.tilt)
  };
}

/** A point given along the axes of the window, from its centre, as a point of the view. */
export function onView({ centre, tilt }: RingWindow, [along, across]: Point): Point {
  const angle = (tilt * Math.PI) / 180;
  const [cos, sin] = [Math.cos(angle), Math.sin(angle)];
  return [centre[0] + along * cos - across * sin, centre[1] + along * sin + across * cos];
}

/** Where a handle is; `gap` is how far the turning handle stands above the window. */
export function gripPoint(ring: RingWindow, grip: Grip, gap = 0): Point {
  const [rx, ry] = ring.axes;
  if (grip === 'width') return onView(ring, [rx, 0]);
  if (grip === 'height') return onView(ring, [0, ry]);
  if (grip === 'turn') return onView(ring, [0, -ry - gap]);
  return ring.centre;
}

/**
 * The window once `grip` was dragged from `from` to `to`, `start` being the window when the drag
 * began. The ends of the axes keep the distance the pointer took them at.
 */
export function dragged(start: RingWindow, grip: Grip, from: Point, to: Point): RingWindow {
  const [dx, dy] = [to[0] - from[0], to[1] - from[1]];
  if (grip === 'move') {
    return settled({ ...start, centre: [start.centre[0] + dx, start.centre[1] + dy] });
  }
  const angle = (start.tilt * Math.PI) / 180;
  const [cos, sin] = [Math.cos(angle), Math.sin(angle)];
  if (grip === 'width') {
    return settled({ ...start, axes: [start.axes[0] + dx * cos + dy * sin, start.axes[1]] });
  }
  if (grip === 'height') {
    return settled({ ...start, axes: [start.axes[0], start.axes[1] - dx * sin + dy * cos] });
  }
  const direction = ([x, y]: Point) =>
    (Math.atan2(y - start.centre[1], x - start.centre[0]) * 180) / Math.PI;
  return settled({ ...start, tilt: start.tilt + direction(to) - direction(from) });
}

/** The square of the view to show round a window: its left, its top and its side. */
export function closeUp(ring: RingWindow): [number, number, number] {
  const reach = Math.max(...ring.axes) * Math.max(1, ...ring.scales);
  const side = clamp(4 * reach, 120, VIEW_SIDE);
  const start = (centre: number) => clamp(centre - side / 2, 0, VIEW_SIDE - side);
  return [start(ring.centre[0]), start(ring.centre[1]), side];
}
