import type { Preset } from './params';
import {
  DEFAULT_POST_PROCESS,
  postProcessOf,
  tickedSteps,
  type LegacyProjection,
  type PostProcess
} from './post-process';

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
  /**
   * What is done to the textures once the model is made, in the order of the list (ADR 0060):
   * the 2D projection, the head drawn again, the 3D repaint. A 2D projection ticked first is
   * the generation's own, done while it bakes; every other step is a job that follows the model
   * (`afterModel`).
   */
  post: PostProcess;
  /** How much of the drawing of the head the image model draws again, 0.5 to 1 (ADR 0055). */
  headStrength: number;
  /** The relief of the eyelids smoothed before the redrawn head is laid (ADR 0062). */
  smoothEyes: boolean;
  /** For a painter that can: the metalness and roughness painted as well. */
  repaintMaterials: boolean;
  /** Side of the views of the 3D repaint in pixels, when larger than its painter's usual one. */
  repaintViewSize: number | undefined;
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
  post: DEFAULT_POST_PROCESS,
  headStrength: HEAD_STRENGTH.default,
  smoothEyes: true,
  repaintMaterials: true,
  repaintViewSize: undefined,
  ...DEFAULT_ADVANCED_MODEL_OPTIONS
};

export function modelOptionsOf(value: unknown): ModelOptions {
  const options = value as (Partial<ModelOptions> & LegacyProjection) | null;
  return {
    count: options?.count === 'custom' ? 'custom' : 'preset',
    faces: typeof options?.faces === 'number' ? options.faces : DEFAULT_MODEL_OPTIONS.faces,
    normalMap: options?.normalMap !== false,
    straighten: options?.straighten !== false,
    post: postProcessOf(options?.post, options),
    headStrength:
      typeof options?.headStrength === 'number' &&
      options.headStrength >= HEAD_STRENGTH.min &&
      options.headStrength <= HEAD_STRENGTH.max
        ? options.headStrength
        : HEAD_STRENGTH.default,
    smoothEyes: options?.smoothEyes !== false,
    repaintMaterials: options?.repaintMaterials !== false,
    repaintViewSize:
      typeof options?.repaintViewSize === 'number' ? options.repaintViewSize : undefined,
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
    // The generation projects the picture itself when that is the first thing asked of the
    // textures. Later in the list, the projection is a job that follows the model.
    ...(fields.reproject && { reproject: tickedSteps(options.post)[0] === '2d' }),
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
