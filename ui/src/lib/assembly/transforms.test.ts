import { describe, expect, it } from 'vitest';
import {
  composeTransform,
  decomposeTransform,
  IDENTITY_TRANSFORM,
  roundTransform,
  type Transform
} from './transforms';

describe('assembly transforms', () => {
  it('serializes translation in the last column of a row-major matrix', () => {
    expect(composeTransform({ ...IDENTITY_TRANSFORM, position: [1, 2, 3] })).toEqual([
      1, 0, 0, 1, 0, 1, 0, 2, 0, 0, 1, 3, 0, 0, 0, 1
    ]);
  });

  it('mirrors only X and preserves the determinant sign on decomposition', () => {
    const rows = composeTransform({ ...IDENTITY_TRANSFORM, scale: 2, mirror: true });
    expect([rows[0], rows[5], rows[10]]).toEqual([-2, 2, 2]);
    expect(decomposeTransform(rows)).toMatchObject({ mirror: true, scale: 2 });
  });

  it.each([false, true])('round-trips an XYZ transform with mirror %s', (mirror) => {
    const transform: Transform = {
      position: [-0.281, 1.409, -3.27],
      rotation: [30, -40, 10.2],
      scale: 0.725,
      mirror
    };
    const rows = composeTransform(transform);
    expect(roundTransform(decomposeTransform(rows))).toEqual(transform);
    expect(
      roundTransform({
        ...transform,
        position: [0.12345, 0, 0],
        rotation: [45.556, 0, 0],
        scale: 1.23456
      })
    ).toMatchObject({ position: [0.123, 0, 0], rotation: [45.6, 0, 0], scale: 1.235 });
  });
});
