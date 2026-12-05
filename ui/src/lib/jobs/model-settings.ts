import type { Preset } from './params';

export interface ModelOptions {
  count: 'preset' | 'custom';
  faces: number | undefined;
  normalMap: boolean;
  straighten: boolean;
  reproject: boolean;
}

export const DEFAULT_MODEL_OPTIONS: ModelOptions = {
  count: 'preset',
  faces: 20000,
  normalMap: true,
  straighten: true,
  reproject: true
};

export function modelOptionsOf(value: unknown): ModelOptions {
  const options = value as Partial<ModelOptions> | null;
  return {
    count: options?.count === 'custom' ? 'custom' : 'preset',
    faces: typeof options?.faces === 'number' ? options.faces : DEFAULT_MODEL_OPTIONS.faces,
    normalMap: options?.normalMap !== false,
    straighten: options?.straighten !== false,
    reproject: options?.reproject !== false
  };
}

export function presetFaces(preset: Preset): number {
  return preset === 'game' ? 60000 : 500000;
}

export function modelFields(schema: Record<string, unknown> | undefined) {
  const properties = schema?.properties as Record<string, unknown> | undefined;
  const faces = properties?.faces as { minimum?: number; maximum?: number } | undefined;
  return {
    faces: faces ? { min: faces.minimum ?? 2000, max: faces.maximum ?? 500000 } : undefined,
    normalMap: !!properties?.normal_map,
    straighten: !!properties?.straighten,
    reproject: !!properties?.reproject
  };
}

export function modelOptionsParams(options: ModelOptions, fields: ReturnType<typeof modelFields>) {
  const { faces } = fields;
  return {
    ...(faces && options.count === 'custom' && { faces: options.faces }),
    ...(fields.normalMap && { normal_map: options.normalMap }),
    ...(fields.straighten && { straighten: options.straighten }),
    ...(fields.reproject && { reproject: options.reproject })
  };
}

export function validModelOptions(options: ModelOptions, fields: ReturnType<typeof modelFields>) {
  const { faces } = fields;
  if (!faces || options.count !== 'custom') return true;
  return (
    options.faces !== undefined &&
    Number.isInteger(options.faces) &&
    options.faces >= faces.min &&
    options.faces <= faces.max
  );
}
