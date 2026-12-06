import { Euler, MathUtils, Matrix4, Quaternion, Vector3 } from 'three';

export type Axes = [number, number, number];

export interface Transform {
  position: Axes;
  rotation: Axes;
  scale: number;
  mirror: boolean;
}

export const IDENTITY_TRANSFORM: Transform = {
  position: [0, 0, 0],
  rotation: [0, 0, 0],
  scale: 1,
  mirror: false
};

export const rounded = (value: number, precision: number) =>
  Math.round(value * precision) / precision;

export function roundTransform({ position, rotation, scale, mirror }: Transform): Transform {
  return {
    position: position.map((value) => rounded(value, 1000)) as Axes,
    rotation: rotation.map((value) => rounded(value, 10)) as Axes,
    scale: Math.max(0.001, rounded(scale, 1000)),
    mirror
  };
}

export function eulerOf([x, y, z]: Axes) {
  return new Euler(MathUtils.degToRad(x), MathUtils.degToRad(y), MathUtils.degToRad(z), 'XYZ');
}

export function scaledAxes(scale: number, mirror: boolean): Axes {
  return [mirror ? -scale : scale, scale, scale];
}

/** Three stores matrices by column. The assembly worker reads them by row. */
export function composeTransform(transform: Transform): number[] {
  return new Matrix4()
    .compose(
      new Vector3(...transform.position),
      new Quaternion().setFromEuler(eulerOf(transform.rotation)),
      new Vector3(...scaledAxes(transform.scale, transform.mirror))
    )
    .transpose()
    .toArray()
    .map((value) => (value === 0 ? 0 : value));
}

export function decomposeTransform(rows: readonly number[]): Transform {
  const position = new Vector3();
  const rotation = new Quaternion();
  const scale = new Vector3();
  new Matrix4().fromArray(rows).transpose().decompose(position, rotation, scale);
  const euler = new Euler().setFromQuaternion(rotation, 'XYZ');
  return {
    position: position.toArray(),
    rotation: [euler.x, euler.y, euler.z].map(MathUtils.radToDeg) as Axes,
    scale: Math.abs(scale.y),
    mirror: scale.x < 0
  };
}

function finiteAxes(value: unknown): value is Axes {
  return Array.isArray(value) && value.length === 3 && value.every(Number.isFinite);
}

export function isTransform(value: unknown): value is Transform {
  if (!value || typeof value !== 'object') return false;
  const transform = value as Partial<Transform>;
  return (
    finiteAxes(transform.position) &&
    finiteAxes(transform.rotation) &&
    typeof transform.scale === 'number' &&
    Number.isFinite(transform.scale) &&
    transform.scale > 0 &&
    typeof transform.mirror === 'boolean'
  );
}
