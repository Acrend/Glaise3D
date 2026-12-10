import { describe, expect, it } from 'vitest';
import {
  advancedModelOptionsParams,
  DEFAULT_MODEL_OPTIONS,
  modelFields,
  modelOptionsOf,
  modelOptionsParams,
  validModelOptions,
  type ModelOptions
} from './model-settings';
import { postProcessKey, withPostProcessKey } from './post-process';
import { applyModelPreset, matchesModelPreset, modelPresetOf, parseModelPreset } from './presets';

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
    const stored = { count: 'custom', faces: 12000, normalMap: false };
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

describe('the post-process of the textures', () => {
  const fields = modelFields({ properties: { reproject: {} } });
  const withSteps = (key: string) => ({
    ...DEFAULT_MODEL_OPTIONS,
    post: withPostProcessKey(DEFAULT_MODEL_OPTIONS.post, key)
  });

  it('is the 2D projection alone by default, done by the generation itself', () => {
    expect(postProcessKey(DEFAULT_MODEL_OPTIONS.post)).toBe('2d');
    expect(modelOptionsParams(DEFAULT_MODEL_OPTIONS, fields)).toEqual({ reproject: true });
    expect(modelOptionsParams(withSteps(''), fields)).toEqual({ reproject: false });
  });

  it('lets the generation project only when the 2D projection is the first step', () => {
    expect(modelOptionsParams(withSteps('2d,head,3d'), fields)).toEqual({ reproject: true });
    // After another step the projection is a job of its own, on the model of that step.
    for (const key of ['3d,2d', 'head,2d', '3d', 'head,3d,2d']) {
      expect(modelOptionsParams(withSteps(key), fields), key).toEqual({ reproject: false });
    }
  });

  it('is read back from what the browser kept, before the list as well', () => {
    const stored = modelOptionsOf(JSON.parse(JSON.stringify(withSteps('head,3d'))));
    expect(postProcessKey(stored.post)).toBe('head,3d');
    expect(modelOptionsOf({}).repaintMaterials).toBe(true);
    expect(modelOptionsOf({}).repaintViewSize).toBeUndefined();
    expect(modelOptionsOf({ repaintViewSize: 1536 }).repaintViewSize).toBe(1536);
    expect(modelOptionsOf({ repaintViewSize: 'large' }).repaintViewSize).toBeUndefined();
    // One projection at a time, as the options were kept before the list.
    const before = (saved: object) => postProcessKey(modelOptionsOf(saved).post);
    expect(before({ reproject: false })).toBe('');
    expect(before({ reproject: true, headProject: true })).toBe('head');
    expect(before({ reproject: true, repaint: true })).toBe('3d');
    expect(before({ repaint: true, repaintOnTop: true, repaintMaterials: false })).toBe('3d,2d');
  });

  it('is saved in a preset with its order, and read from a preset of before the list', () => {
    const value = modelPresetOf('all_round', 1024, withSteps('3d,2d'));
    const read = parseModelPreset(JSON.parse(JSON.stringify(value)));
    expect(read?.postProcess).toBe('3d,2d');
    const applied = applyModelPreset(read!, withSteps('head'));
    expect(postProcessKey(applied.post)).toBe('3d,2d');
    expect(matchesModelPreset(read!, 'all_round', 1024, applied)).toBe(true);
    expect(matchesModelPreset(read!, 'all_round', 1024, withSteps('2d,3d'))).toBe(false);

    const old = { preset: 'game', faces: 60000, textureSize: 2048 };
    expect(parseModelPreset({ ...old, reproject: true, repaint: true })?.postProcess).toBe('3d');
    expect(parseModelPreset({ ...old, reproject: true, repaint: false })?.postProcess).toBe('2d');
    expect(parseModelPreset({ ...old, reproject: false, repaint: false })?.postProcess).toBe('');
    // A preset that never named the projection leaves the list as it is.
    const silent = parseModelPreset(old)!;
    expect(silent).not.toHaveProperty('postProcess');
    expect(postProcessKey(applyModelPreset(silent, withSteps('head,3d')).post)).toBe('head,3d');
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

describe('the strength of the head drawn again', () => {
  it('keeps a value in its range and falls back on the usual one', () => {
    expect(DEFAULT_MODEL_OPTIONS.headStrength).toBe(0.985);
    expect(modelOptionsOf({ headStrength: 0.95 }).headStrength).toBe(0.95);
    expect(modelOptionsOf({ headStrength: 3 }).headStrength).toBe(0.985);
  });

  it('smooths the eyelids unless told not to, older saved options included', () => {
    expect(DEFAULT_MODEL_OPTIONS.smoothEyes).toBe(true);
    expect(modelOptionsOf({}).smoothEyes).toBe(true);
    expect(modelOptionsOf({ smoothEyes: false }).smoothEyes).toBe(false);
  });
});
