import { describe, expect, it } from 'vitest';
import {
  DEFAULT_VIEW_MODE,
  VIEW_MODES,
  ViewerError,
  clampPixelRatio,
  clipSampleTimes,
  clipPlanes,
  frameDelta,
  followFrame,
  frameDistance,
  startsPlaying,
  usableRadius,
  zoomLimits
} from './logic';

describe('frameDistance', () => {
  it('places a unit sphere so that it fits the vertical field of view', () => {
    // 90 degrees: half angle 45, sin = sqrt(2) / 2, so the distance is margin * sqrt(2).
    expect(frameDistance(1, 90, 1)).toBeCloseTo(1.15 * Math.SQRT2, 6);
  });

  it('scales with the radius', () => {
    expect(frameDistance(4, 50, 1.5)).toBeCloseTo(4 * frameDistance(1, 50, 1.5), 6);
  });

  it('backs off on a portrait canvas, where the width is the limit', () => {
    expect(frameDistance(1, 50, 0.5)).toBeGreaterThan(frameDistance(1, 50, 1.5));
  });

  it('does not change once the canvas is wider than tall', () => {
    expect(frameDistance(1, 50, 2)).toBeCloseTo(frameDistance(1, 50, 3), 6);
  });
});

describe('followFrame', () => {
  const position = [3, 2, 4] as const;
  const target = [0, 1, 0] as const;

  it('leaves the camera alone when the new model sits where the old one was', () => {
    const frame = { center: [0, 1, 0] as const, radius: 2 };
    expect(followFrame(frame, frame, position, target)).toEqual({ position, target });
  });

  it('moves and scales the view with a model that is elsewhere and larger', () => {
    const view = followFrame(
      { center: [0, 1, 0], radius: 2 },
      { center: [10, 0, -5], radius: 6 },
      position,
      target
    );
    expect(view.target).toEqual([10, 0, -5]);
    expect(view.position).toEqual([19, 3, 7]);
  });
});

describe('clipPlanes', () => {
  const radius = 2;
  const distance = frameDistance(radius, 35, 1.4);
  const { closest, farthest } = zoomLimits(radius, distance);
  const { near, far } = clipPlanes(radius, farthest);

  it('keeps the whole model between the planes at the starting distance', () => {
    expect(near).toBeLessThan(distance - radius);
    expect(far).toBeGreaterThan(distance + radius);
  });

  it('does not cut the model open when the camera is as close as it may go', () => {
    // The nearest thing the camera can look at from there is closer than the target itself.
    expect(near).toBeLessThan(closest / 2);
  });

  it('still shows the model when the camera is as far as it may go', () => {
    expect(far).toBeGreaterThan(farthest + radius);
  });

  it('never lets the near plane reach zero, and keeps the depth range reasonable', () => {
    expect(near).toBeGreaterThan(0);
    expect(far / near).toBeLessThan(10_000);
  });
});

describe('clampPixelRatio', () => {
  it('caps high densities at 2', () => {
    expect(clampPixelRatio(3)).toBe(2);
  });

  it('keeps lower ones', () => {
    expect(clampPixelRatio(1.25)).toBe(1.25);
  });

  it('falls back to 1 on nonsense', () => {
    expect(clampPixelRatio(0)).toBe(1);
    expect(clampPixelRatio(Number.NaN)).toBe(1);
  });
});

describe('clipSampleTimes', () => {
  it('spreads the moments over the clip, both ends included', () => {
    expect(clipSampleTimes(2, 5)).toEqual([0, 0.5, 1, 1.5, 2]);
    expect(clipSampleTimes(1.97)).toHaveLength(12);
    expect(clipSampleTimes(1.97).at(-1)).toBeCloseTo(1.97, 9);
  });

  it('looks at a clip without a length once', () => {
    expect(clipSampleTimes(0)).toEqual([0]);
    expect(clipSampleTimes(Number.NaN)).toEqual([0]);
  });
});

describe('usableRadius', () => {
  it('replaces an empty or invalid radius', () => {
    expect(usableRadius(0)).toBe(1);
    expect(usableRadius(Number.POSITIVE_INFINITY)).toBe(1);
    expect(usableRadius(2.5)).toBe(2.5);
  });
});

describe('view modes', () => {
  it('lists four distinct modes, starting with the default', () => {
    expect(new Set(VIEW_MODES).size).toBe(4);
    expect(VIEW_MODES[0]).toBe(DEFAULT_VIEW_MODE);
  });

  it('carries the kind of a viewer error', () => {
    const error = new ViewerError('webgl');
    expect(error.kind).toBe('webgl');
    expect(error).toBeInstanceOf(Error);
  });
});

describe('startsPlaying', () => {
  it('plays unless the person asked for less motion', () => {
    expect(startsPlaying(false)).toBe(true);
    expect(startsPlaying(true)).toBe(false);
  });
});

describe('frameDelta', () => {
  it('moves nothing on the first frame after a start or a pause', () => {
    expect(frameDelta(null, 5000)).toBe(0);
  });

  it('is the time since the last frame, in seconds', () => {
    expect(frameDelta(1000, 1016)).toBeCloseTo(0.016, 6);
  });

  it('does not jump after a long gap, nor go back in time', () => {
    expect(frameDelta(0, 60_000)).toBe(0.25);
    expect(frameDelta(2000, 1000)).toBe(0);
  });
});
