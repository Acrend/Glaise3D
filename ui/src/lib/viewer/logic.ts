// The parts of the viewer that need no WebGL: they are plain functions, tested on their own.

/** The ways to look at a model. Switching never reloads the file. */
export const VIEW_MODES = ['textured', 'colour', 'clay', 'wireframe'] as const;
export type ViewMode = (typeof VIEW_MODES)[number];
export const DEFAULT_VIEW_MODE: ViewMode = 'textured';

/** Above 2, a phone screen costs four times the pixels for no visible gain. */
export const MAX_PIXEL_RATIO = 2;

/** Room left around the model, so that it does not touch the edges of the frame. */
const FRAME_MARGIN = 1.15;

/**
 * Why the viewer could not show a model: `webgl` (no usable graphics context on this browser)
 * or `load` (the file could not be fetched or parsed). The interface words each differently.
 */
export class ViewerError extends Error {
  readonly kind: 'webgl' | 'load';

  constructor(kind: 'webgl' | 'load', cause?: unknown) {
    super(cause instanceof Error ? cause.message : `viewer error: ${kind}`, { cause });
    this.name = 'ViewerError';
    this.kind = kind;
  }
}

/**
 * Distance from the target at which a sphere of the given radius fits entirely in the view,
 * whichever of the two directions (height or width) is the narrower one.
 *
 * @param radius radius of the bounding sphere
 * @param verticalFovDegrees vertical field of view of the camera
 * @param aspect width divided by height of the canvas
 */
export function frameDistance(radius: number, verticalFovDegrees: number, aspect: number): number {
  const halfVertical = (verticalFovDegrees * Math.PI) / 360;
  const halfHorizontal = Math.atan(Math.tan(halfVertical) * aspect);
  const narrowest = Math.min(halfVertical, halfHorizontal);
  return (radius * FRAME_MARGIN) / Math.sin(narrowest);
}

export type Point = readonly [number, number, number];

/** What the camera frames: the sphere around a model, or around the room its clip takes. */
export interface Frame {
  center: Point;
  radius: number;
}

/**
 * Where the camera and the point it looks at go when a model replaces another of the same
 * creation: the same view of the new model. The files of one creation share neither origin nor
 * size (a rig is not where its model was, a clip that walks takes more room than one that
 * waits), so a camera left where it was would look beside the model or see it small.
 */
export function followFrame(
  from: Frame,
  to: Frame,
  position: Point,
  target: Point
): { position: Point; target: Point } {
  const scale = to.radius / from.radius;
  const moved = (point: Point): Point => [
    to.center[0] + (point[0] - from.center[0]) * scale,
    to.center[1] + (point[1] - from.center[1]) * scale,
    to.center[2] + (point[2] - from.center[2]) * scale
  ];
  return { position: moved(position), target: moved(target) };
}

/** How close to its target and how far from it the camera may go, from the framing distance. */
export function zoomLimits(
  radius: number,
  distance: number
): { closest: number; farthest: number } {
  return { closest: radius * 0.2, farthest: distance * 4 };
}

/**
 * Near and far planes that hold for every position the controls allow, not only the first one:
 * planes fitted to the starting distance cut the model open as soon as the user zooms in, and
 * make it vanish when zooming out.
 *
 * @param radius radius of the bounding sphere
 * @param farthest the largest distance between the camera and its target
 */
export function clipPlanes(radius: number, farthest: number): { near: number; far: number } {
  // The target can be moved off the centre by a few radii: the far plane leaves room for that.
  return { near: radius / 100, far: farthest + radius * 4 };
}

/** The device pixel ratio to render with. */
export function clampPixelRatio(devicePixelRatio: number, cap = MAX_PIXEL_RATIO): number {
  if (!Number.isFinite(devicePixelRatio) || devicePixelRatio <= 0) return 1;
  return Math.min(devicePixelRatio, cap);
}

/** A radius that is safe to divide by: a model reduced to a point is framed like a unit one. */
export function usableRadius(radius: number): number {
  return Number.isFinite(radius) && radius > 0 ? radius : 1;
}

/**
 * The moments of a clip at which the model is looked at to know how much room the movement
 * takes: evenly spread, both ends included. A clip without a length is one moment.
 */
export function clipSampleTimes(duration: number, samples = 12): number[] {
  if (!Number.isFinite(duration) || duration <= 0 || samples < 2) return [0];
  return Array.from({ length: samples }, (_, index) => (duration * index) / (samples - 1));
}

/**
 * Whether a clip starts playing. A person who asked their system for less motion gets the first
 * pose and a Play button instead of a loop that moves by itself.
 */
export function startsPlaying(prefersReducedMotion: boolean): boolean {
  return !prefersReducedMotion;
}

/** The longest a frame may count for when a clip advances: after a hidden tab, it must not jump. */
export const MAX_FRAME_SECONDS = 0.25;

/**
 * How far a clip advances at a frame, from the time of the last frame drawn while playing
 * (null when it was not playing: the first frame after a pause moves nothing).
 */
export function frameDelta(previousMs: number | null, nowMs: number): number {
  if (previousMs === null) return 0;
  return Math.min(Math.max((nowMs - previousMs) / 1000, 0), MAX_FRAME_SECONDS);
}
