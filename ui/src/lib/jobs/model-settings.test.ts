import { describe, expect, it } from 'vitest';
import {
  advancedModelOptionsParams,
  DEFAULT_MODEL_OPTIONS,
  modelFields,
  modelOptionsOf,
  modelOptionsParams,
  projectionOf,
  validModelOptions,
  withProjection,
  type ModelOptions
} from './model-settings';
import { applyModelPreset, modelPresetOf, parseModelPreset } from './presets';

const exportProperties = {
  texture_size: { enum: [null, 1024, 2048, 4096] },
  smoothing: { minimum: 0, maximum: 40 },
  sharpness: { minimum: 0, maximum: 1 },
  crisp_metal: { type: 'boolean' },
  remove_hidden_walls: { type: 'boolean', default: true },
  loose_pieces: { minimum: 0, maximum: 0.02, default: 0.001 },
  close_openings: { type: 'boolean', default: false }
};

const generationProperties = {
  ...exportProperties,
  geometry_steps: { minimum: 4, maximum: 50 },
  geometry_guidance: { minimum: 1, maximum: 12 }
};

const advancedOptions = {
  ...DEFAULT_MODEL_OPTIONS,
  textureSize: 1024,
  smoothing: 8,
  sharpness: 0.35,
  crispMetal: true,
  removeHiddenWalls: false,
  loosePieces: 0.015,
  closeOpenings: true,
  geometrySteps: 12,
  geometryGuidance: 7.5
};

describe('shape options from the task manifest', () => {
  it('keeps older workers compatible', () => {
    const fields = modelFields({ properties: { preset: {} } });
    expect(modelOptionsParams(advancedOptions, fields)).toEqual({});
    expect(
      validModelOptions({ ...DEFAULT_MODEL_OPTIONS, count: 'custom', faces: undefined }, fields)
    ).toBe(true);
  });

  it('sends only advertised fields and honours the worker range', () => {
    const fields = modelFields({
      properties: {
        faces: { minimum: 2000, maximum: 2000000 },
        normal_map: { type: 'boolean' }
      }
    });
    const options = {
      ...DEFAULT_MODEL_OPTIONS,
      count: 'custom',
      faces: 2000000,
      normalMap: false
    } as const;
    expect(modelOptionsParams(options, fields)).toEqual({ faces: 2000000, normal_map: false });
    expect(validModelOptions(options, fields)).toBe(true);
    for (const faces of [undefined, 1999, 2000001, 2500.5]) {
      expect(validModelOptions({ ...options, faces }, fields)).toBe(false);
    }
    expect(modelOptionsParams(DEFAULT_MODEL_OPTIONS, fields)).toEqual({ normal_map: true });
  });

  it('loads older saved choices with neutral advanced settings', () => {
    const stored = { count: 'custom', faces: 12000, normalMap: false, reproject: false };
    expect(modelOptionsOf(stored)).toEqual({ ...DEFAULT_MODEL_OPTIONS, ...stored });
    expect(modelOptionsOf(null)).toEqual(DEFAULT_MODEL_OPTIONS);
    expect(modelOptionsOf(JSON.parse(JSON.stringify(advancedOptions)))).toEqual(advancedOptions);
  });

  it('leaves neutral advanced settings out of the request', () => {
    const fields = modelFields({
      properties: { ...generationProperties, normal_map: {}, straighten: {}, reproject: {} }
    });
    const params = { normal_map: true, straighten: true, reproject: true };
    expect(modelOptionsParams(DEFAULT_MODEL_OPTIONS, fields)).toEqual(params);
    expect(modelOptionsParams({ ...DEFAULT_MODEL_OPTIONS, smoothing: undefined }, fields)).toEqual(
      params
    );
    expect(validModelOptions(DEFAULT_MODEL_OPTIONS, fields)).toBe(true);
  });

  it('uses the advertised texture sizes, skipping null', () => {
    const fields = modelFields({ properties: { texture_size: { enum: [null, 512, 2048] } } });
    expect(fields.textureSize).toEqual([512, 2048]);
    expect(validModelOptions({ ...advancedOptions, textureSize: 512 }, fields)).toBe(true);
    expect(validModelOptions(advancedOptions, fields)).toBe(false);
    expect(validModelOptions(DEFAULT_MODEL_OPTIONS, fields)).toBe(true);
  });

  it('uses the advertised minimum and maximum for each numeric setting', () => {
    const fields = modelFields({
      properties: {
        smoothing: { minimum: 2, maximum: 9 },
        sharpness: { minimum: 0.15, maximum: 0.45 },
        loose_pieces: { minimum: 0.01, maximum: 0.018 },
        geometry_steps: { minimum: 8, maximum: 24 },
        geometry_guidance: { minimum: 2.5, maximum: 9 }
      }
    });
    expect(validModelOptions(DEFAULT_MODEL_OPTIONS, fields)).toBe(true);
    expect(validModelOptions(advancedOptions, fields)).toBe(true);
    for (const overrides of [
      { smoothing: 1 },
      { smoothing: 10 },
      { smoothing: 2.5 },
      { sharpness: 0.1 },
      { sharpness: 0.5 },
      { loosePieces: 0.009 },
      { loosePieces: 0.019 },
      { geometrySteps: 7 },
      { geometrySteps: 25 },
      { geometrySteps: 12.5 },
      { geometryGuidance: 2.4 },
      { geometryGuidance: 9.1 }
    ]) {
      expect(validModelOptions({ ...advancedOptions, ...overrides }, fields)).toBe(false);
    }
  });

  it('falls back to the documented limits where a bound is missing', () => {
    expect(
      modelFields({
        properties: {
          texture_size: {},
          smoothing: { maximum: 30 },
          sharpness: {},
          loose_pieces: {},
          geometry_steps: {},
          geometry_guidance: { minimum: 2 }
        }
      })
    ).toMatchObject({
      textureSize: [1024, 2048, 4096],
      smoothing: { min: 0, max: 30 },
      sharpness: { min: 0, max: 1 },
      loosePieces: { min: 0, max: 0.02 },
      geometrySteps: { min: 4, max: 50 },
      geometryGuidance: { min: 2, max: 12 }
    });
  });

  it('serializes and validates geometry settings only when the schema offers them', () => {
    const exportFields = modelFields({ properties: exportProperties });
    const generateFields = modelFields({ properties: generationProperties });
    const exportParams = {
      texture_size: 1024,
      smoothing: 8,
      sharpness: 0.35,
      crisp_metal: true,
      remove_hidden_walls: false,
      loose_pieces: 0.015,
      close_openings: true
    };
    expect(exportFields.geometrySteps).toBeUndefined();
    expect(exportFields.geometryGuidance).toBeUndefined();
    expect(modelOptionsParams(advancedOptions, exportFields)).toEqual(exportParams);
    expect(modelOptionsParams(advancedOptions, generateFields)).toEqual({
      ...exportParams,
      geometry_steps: 12,
      geometry_guidance: 7.5
    });

    const invalidGeometry = { ...advancedOptions, geometrySteps: 2, geometryGuidance: 0.5 };
    expect(validModelOptions(invalidGeometry, exportFields)).toBe(true);
    expect(validModelOptions(invalidGeometry, generateFields)).toBe(false);

    const stepsOnly = modelFields({ properties: { geometry_steps: {} } });
    expect(modelOptionsParams(advancedOptions, stepsOnly)).toEqual({ geometry_steps: 12 });
    const guidanceOnly = modelFields({ properties: { geometry_guidance: {} } });
    expect(modelOptionsParams(advancedOptions, guidanceOnly)).toEqual({ geometry_guidance: 7.5 });
  });

  it('only closes a model automatically for a rig when the worker offers the setting', () => {
    const fields = modelFields({ properties: exportProperties });
    expect(modelOptionsParams(DEFAULT_MODEL_OPTIONS, fields, true)).toEqual({
      close_openings: true
    });
    expect(modelOptionsParams(DEFAULT_MODEL_OPTIONS, modelFields(undefined), true)).toEqual({});
  });
});

describe('the projection of the picture', () => {
  const fields = modelFields({ properties: { reproject: {} } });

  it('is 2D by default, and 3D keeps the 2D choice to go back to', () => {
    expect(projectionOf(DEFAULT_MODEL_OPTIONS)).toBe('2d');
    const none = withProjection(DEFAULT_MODEL_OPTIONS, 'none');
    expect(projectionOf(none)).toBe('none');
    expect(modelOptionsParams(none, fields)).toEqual({ reproject: false });
    const painted = withProjection(none, '3d');
    expect(projectionOf(painted)).toBe('3d');
    expect(painted.reproject).toBe(false);
    expect(projectionOf(withProjection(painted, '2d'))).toBe('2d');
  });

  it('leaves the model unprojected when a 3D repaint follows it', () => {
    const painted = withProjection(DEFAULT_MODEL_OPTIONS, '3d');
    expect(painted.reproject).toBe(true);
    expect(modelOptionsParams(painted, fields)).toEqual({ reproject: false });
  });

  it('is read back from what the browser kept and saved in a preset', () => {
    const stored = { repaint: true, repaintMaterials: false, repaintOnTop: true };
    expect(modelOptionsOf(stored)).toMatchObject(stored);
    expect(modelOptionsOf({})).toMatchObject({
      repaint: false,
      repaintMaterials: true,
      repaintOnTop: false
    });
    const painted = withProjection(DEFAULT_MODEL_OPTIONS, '3d');
    const value = modelPresetOf('all_round', 1024, painted);
    expect(parseModelPreset(JSON.parse(JSON.stringify(value)))?.repaint).toBe(true);
    expect(applyModelPreset(value, DEFAULT_MODEL_OPTIONS).repaint).toBe(true);
  });
});

describe('an emptied number field', () => {
  // `bind:value` on an emptied `<input type="number">` writes null, not undefined.
  const fields = modelFields({ properties: generationProperties });
  const emptied = (field: 'smoothing' | 'geometrySteps' | 'geometryGuidance') =>
    ({ ...DEFAULT_MODEL_OPTIONS, [field]: null }) as unknown as ModelOptions;

  it('means the default of the worker: nothing is sent and the options stay valid', () => {
    for (const field of ['smoothing', 'geometrySteps', 'geometryGuidance'] as const) {
      const options = emptied(field);
      expect(advancedModelOptionsParams(options, fields)).toEqual({});
      expect(validModelOptions(options, fields)).toBe(true);
    }
  });

  it('is saved in a preset as no override, which clears one when the preset is applied', () => {
    const saved = (field: 'smoothing' | 'geometrySteps' | 'geometryGuidance') =>
      parseModelPreset(
        JSON.parse(JSON.stringify(modelPresetOf('all_round', 1024, emptied(field))))
      )!;
    const overridden = {
      ...DEFAULT_MODEL_OPTIONS,
      smoothing: 8,
      geometrySteps: 25,
      geometryGuidance: 9
    };
    const applied = (field: 'smoothing' | 'geometrySteps' | 'geometryGuidance') =>
      advancedModelOptionsParams(applyModelPreset(saved(field), overridden), fields);
    expect(applied('smoothing')).not.toHaveProperty('smoothing');
    expect(applied('geometrySteps')).not.toHaveProperty('geometry_steps');
    expect(applied('geometryGuidance')).not.toHaveProperty('geometry_guidance');
  });
});

describe('the projection onto the head only', () => {
  it('is off by default, never on with the projection onto the texture, never a parameter', () => {
    expect(DEFAULT_MODEL_OPTIONS.headProject).toBe(false);
    expect(DEFAULT_MODEL_OPTIONS.headStrength).toBe(0.985);
    expect(modelOptionsOf({ headStrength: 0.95 }).headStrength).toBe(0.95);
    expect(modelOptionsOf({ headStrength: 3 }).headStrength).toBe(0.985);
    const stored = modelOptionsOf({ reproject: true, headProject: true });
    expect(stored).toMatchObject({ reproject: false, headProject: true });
    const fields = modelFields({ properties: { reproject: {} } });
    expect(modelOptionsParams(stored, fields)).toEqual({ reproject: false });
    const preset = { preset: 'game', faces: 60000, textureSize: 2048, reproject: true } as const;
    expect(applyModelPreset(preset, stored)).toMatchObject({ reproject: true, headProject: false });
  });
});
