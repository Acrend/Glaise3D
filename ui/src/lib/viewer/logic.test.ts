import { describe, expect, it } from 'vitest';
import {
  DEFAULT_VIEW_MODE,
  VIEW_MODES,
  ViewerError,
  clampPixelRatio,
  clipPlanes,
  frameDistance,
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
