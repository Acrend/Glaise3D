import { describe, expect, it } from 'vitest';
import {
  DEFAULT_MODEL_OPTIONS,
  modelFields,
  modelOptionsParams,
  validModelOptions
} from './model-settings';

describe('shape options from the task manifest', () => {
  it('keeps older workers compatible', () => {
    const fields = modelFields({ properties: { preset: {} } });
    expect(modelOptionsParams(DEFAULT_MODEL_OPTIONS, fields)).toEqual({});
    expect(
      validModelOptions({ ...DEFAULT_MODEL_OPTIONS, count: 'custom', faces: undefined }, fields)
    ).toBe(true);
  });

  it('sends only advertised fields and honours the worker range', () => {
    const fields = modelFields({
      properties: {
        faces: { minimum: 2000, maximum: 500000 },
        normal_map: { type: 'boolean' }
      }
    });
    const options = {
      ...DEFAULT_MODEL_OPTIONS,
      count: 'custom',
      faces: 500000,
      normalMap: false
    } as const;
    expect(modelOptionsParams(options, fields)).toEqual({ faces: 500000, normal_map: false });
    expect(validModelOptions(options, fields)).toBe(true);
    for (const faces of [undefined, 1999, 500001, 2500.5]) {
      expect(validModelOptions({ ...options, faces }, fields)).toBe(false);
    }
    expect(modelOptionsParams(DEFAULT_MODEL_OPTIONS, fields)).toEqual({ normal_map: true });
  });
});
