import type { Preset } from './params';

interface AdvancedModelOptions {
  textureSize: number | undefined;
  smoothing: number | undefined;
  sharpness: number;
  crispMetal: boolean;
  removeHiddenWalls: boolean;
  loosePieces: number;
  closeOpenings: boolean;
  geometrySteps: number | undefined;
  geometryGuidance: number | undefined;
}

export interface ModelOptions extends AdvancedModelOptions {
  count: 'preset' | 'custom';
  faces: number | undefined;
  normalMap: boolean;
  straighten: boolean;
  /** The 2D projection: the picture projected onto what it sees, by the bake engine. */
  reproject: boolean;
  /**
   * Lay the picture onto the head only, after the head was drawn again sharp (ADR 0055): three
   * jobs after the generation. Not a parameter of the generation, which then runs without
   * `reproject`: the two are never on together.
   */
  headProject: boolean;
  /** How much of the drawing of the head the image model draws again, 0.5 to 1 (ADR 0055). */
  headStrength: number;
  /** The 3D projection: a repaint of every side follows the model (`reproject` is kept for 2D). */
  repaint: boolean;
  /** For a painter that can: the metalness and roughness painted as well. */
  repaintMaterials: boolean;
  /** After a 3D repaint, the picture projected on top of it as the 2D projection does. */
  repaintOnTop: boolean;
}

/**
 * How the picture reaches the texture: not at all, projected onto the front (2D), laid onto the
 * head only after the head is drawn again (ADR 0055), or painted again on every side (3D). Only
 * one at a time.
 */
export type Projection = 'none' | '2d' | 'head' | '3d';
export const PROJECTIONS: readonly Projection[] = ['none', '2d', 'head', '3d'];

export function projectionOf(options: ModelOptions): Projection {
  if (options.repaint) return '3d';
  if (options.headProject) return 'head';
  return options.reproject ? '2d' : 'none';
}

/** The options with `projection` chosen. Choosing 3D keeps the 2D setting for a way back. */
export function withProjection(options: ModelOptions, projection: Projection): ModelOptions {
  if (projection === '3d') return { ...options, repaint: true, headProject: false };
  return {
    ...options,
    repaint: false,
    headProject: projection === 'head',
    reproject: projection === '2d'
  };
}

export const HEAD_STRENGTH = { min: 0.9, max: 1, step: 0.005, default: 0.985 };

export const DEFAULT_ADVANCED_MODEL_OPTIONS: AdvancedModelOptions = {
  textureSize: undefined,
  smoothing: 0,
  sharpness: 0,
  crispMetal: false,
  removeHiddenWalls: true,
  loosePieces: 0.001,
  closeOpenings: false,
  geometrySteps: undefined,
  geometryGuidance: undefined
};

export const DEFAULT_MODEL_OPTIONS: ModelOptions = {
  count: 'preset',
  faces: 20000,
  normalMap: true,
  straighten: true,
  reproject: true,
  headProject: false,
  headStrength: HEAD_STRENGTH.default,
  repaint: false,
  repaintMaterials: true,
  repaintOnTop: false,
  ...DEFAULT_ADVANCED_MODEL_OPTIONS
};

export function modelOptionsOf(value: unknown): ModelOptions {
  const options = value as Partial<ModelOptions> | null;
  return {
    count: options?.count === 'custom' ? 'custom' : 'preset',
    faces: typeof options?.faces === 'number' ? options.faces : DEFAULT_MODEL_OPTIONS.faces,
    normalMap: options?.normalMap !== false,
    straighten: options?.straighten !== false,
    reproject: options?.reproject !== false && options?.headProject !== true,
    // One projection at a time: a 3D repaint wins over the head, as `projectionOf` reads them.
    headProject: options?.headProject === true && options?.repaint !== true,
    headStrength:
      typeof options?.headStrength === 'number' &&
      options.headStrength >= HEAD_STRENGTH.min &&
      options.headStrength <= HEAD_STRENGTH.max
        ? options.headStrength
        : HEAD_STRENGTH.default,
    repaint: options?.repaint === true,
    repaintMaterials: options?.repaintMaterials !== false,
    repaintOnTop: options?.repaintOnTop === true,
    textureSize: typeof options?.textureSize === 'number' ? options.textureSize : undefined,
    smoothing:
      typeof options?.smoothing === 'number'
        ? options.smoothing
        : DEFAULT_ADVANCED_MODEL_OPTIONS.smoothing,
    sharpness:
      typeof options?.sharpness === 'number'
        ? options.sharpness
        : DEFAULT_ADVANCED_MODEL_OPTIONS.sharpness,
    crispMetal: options?.crispMetal === true,
    removeHiddenWalls: options?.removeHiddenWalls !== false,
    loosePieces:
      typeof options?.loosePieces === 'number'
        ? options.loosePieces
        : DEFAULT_ADVANCED_MODEL_OPTIONS.loosePieces,
    closeOpenings: options?.closeOpenings === true,
    geometrySteps: typeof options?.geometrySteps === 'number' ? options.geometrySteps : undefined,
    geometryGuidance:
      typeof options?.geometryGuidance === 'number' ? options.geometryGuidance : undefined
  };
}

export function presetFaces(preset: Preset): number {
  return preset === 'game' ? 60000 : 500000;
}

export function presetTextureSize(preset: Preset): number {
  return preset === 'game' ? 2048 : 4096;
}

interface NumericProperty {
  minimum?: number;
  maximum?: number;
  enum?: readonly unknown[];
}

function bounds(property: NumericProperty | undefined, min: number, max: number) {
  return property ? { min: property.minimum ?? min, max: property.maximum ?? max } : undefined;
}

export function modelFields(schema: Record<string, unknown> | undefined) {
  const properties = schema?.properties as Record<string, NumericProperty | undefined> | undefined;
  const textureSize = properties?.texture_size;
  return {
    faces: bounds(properties?.faces, 2000, 500000),
    normalMap: !!properties?.normal_map,
    straighten: !!properties?.straighten,
    reproject: !!properties?.reproject,
    textureSize: textureSize
      ? (textureSize.enum ?? [1024, 2048, 4096]).filter(
          (size): size is number =>
            typeof size === 'number' &&
            (textureSize.minimum === undefined || size >= textureSize.minimum) &&
            (textureSize.maximum === undefined || size <= textureSize.maximum)
        )
      : undefined,
    smoothing: bounds(properties?.smoothing, 0, 40),
    sharpness: bounds(properties?.sharpness, 0, 1),
    crispMetal: !!properties?.crisp_metal,
    removeHiddenWalls: !!properties?.remove_hidden_walls,
    loosePieces: bounds(properties?.loose_pieces, 0, 0.02),
    closeOpenings: !!properties?.close_openings,
    geometrySteps: bounds(properties?.geometry_steps, 4, 50),
    geometryGuidance: bounds(properties?.geometry_guidance, 1, 12)
  };
}

type ModelFields = ReturnType<typeof modelFields>;

// An emptied number field means "the worker's default": `bind:value` writes null into the options
// when the user clears the field, so the numbers below test for null as well as undefined (`!=`).
// The null stays in the form while the user types: a field half typed ("1e") also reads as null,
// and the native validation of the form refuses to submit it.
export function advancedModelOptionsParams(
  options: ModelOptions,
  fields: ModelFields,
  forRig = false
) {
  return {
    ...(fields.textureSize &&
      options.textureSize !== undefined && { texture_size: options.textureSize }),
    ...(fields.smoothing &&
      options.smoothing != null &&
      options.smoothing !== 0 && { smoothing: options.smoothing }),
    ...(fields.sharpness && options.sharpness !== 0 && { sharpness: options.sharpness }),
    ...(fields.crispMetal && options.crispMetal && { crisp_metal: options.crispMetal }),
    ...(fields.removeHiddenWalls && !options.removeHiddenWalls && { remove_hidden_walls: false }),
    ...(fields.loosePieces &&
      options.loosePieces !== DEFAULT_ADVANCED_MODEL_OPTIONS.loosePieces && {
        loose_pieces: options.loosePieces
      }),
    ...(fields.closeOpenings && (forRig || options.closeOpenings) && { close_openings: true }),
    ...(fields.geometrySteps &&
      options.geometrySteps != null && { geometry_steps: options.geometrySteps }),
    ...(fields.geometryGuidance &&
      options.geometryGuidance != null && { geometry_guidance: options.geometryGuidance })
  };
}

export function modelOptionsParams(options: ModelOptions, fields: ModelFields, forRig = false) {
  const { faces } = fields;
  return {
    ...(faces && options.count === 'custom' && { faces: options.faces }),
    ...(fields.normalMap && { normal_map: options.normalMap }),
    ...(fields.straighten && { straighten: options.straighten }),
    // With a 3D repaint to follow, the model is not projected first: the repaint may project the
    // picture on top of its own painting.
    ...(fields.reproject && { reproject: options.reproject && !options.repaint }),
    ...advancedModelOptionsParams(options, fields, forRig)
  };
}

function validNumber(
  value: number | undefined,
  range: ReturnType<typeof bounds>,
  whole = false
): boolean {
  return (
    value === undefined ||
    !range ||
    (value >= range.min && value <= range.max && (!whole || Number.isInteger(value)))
  );
}

export function validModelOptions(options: ModelOptions, fields: ModelFields) {
  const { faces } = fields;
  const advanced = advancedModelOptionsParams(options, fields);
  return (
    (!faces ||
      options.count !== 'custom' ||
      (options.faces !== undefined && validNumber(options.faces, faces, true))) &&
    (advanced.texture_size === undefined || fields.textureSize?.includes(advanced.texture_size)) &&
    validNumber(advanced.smoothing, fields.smoothing, true) &&
    validNumber(advanced.sharpness, fields.sharpness) &&
    validNumber(advanced.loose_pieces, fields.loosePieces) &&
    validNumber(advanced.geometry_steps, fields.geometrySteps, true) &&
    validNumber(advanced.geometry_guidance, fields.geometryGuidance)
  );
}
