import { describe, expect, it } from 'vitest';
import { factText, shapeSettingFacts, shownFacts } from './facts';

describe('shownFacts', () => {
  it('leaves out the paths a job started from and keeps the order', () => {
    const metadata = {
      seed: 7,
      source_image: 'jobs/a/image.png',
      face_count: 10,
      source_latent: 'x',
      source_model: 'jobs/m/model.glb',
      source_rig: 'jobs/r/rig.glb'
    };
    expect(shownFacts(metadata).map(([key]) => key)).toEqual(['seed', 'face_count']);
  });

  it('is empty without metadata', () => {
    expect(shownFacts(undefined)).toEqual([]);
  });
});

describe('factText', () => {
  it('separates the thousands of a count, in the language of the interface', () => {
    expect(factText('face_count', 499998, 'en')).toBe('499,998');
    expect(factText('raw_face_count', 1234567, 'fr')).toMatch(/^1\s234\s567$/);
    expect(factText('texture_size', 1024, 'en')).toBe('1,024');
    expect(factText('sharpness', 0.35, 'fr')).toBe('0,35');
  });

  it('never separates a seed', () => {
    expect(factText('seed', 3887959146, 'en')).toBe('3887959146');
  });

  it('shows a coverage as a percentage', () => {
    expect(factText('uv_coverage', 0.558, 'en')).toBe('56%');
  });

  it('shows the length of a clip in seconds', () => {
    expect(factText('duration_s', 2, 'en')).toBe('2 s');
    expect(factText('duration_s', 2.54, 'en')).toBe('2.5 s');
  });

  it('shows anything else as it came', () => {
    expect(factText('preset', 'game', 'en')).toBe('game');
    expect(factText('face_count', 'many', 'en')).toBe('many');
    expect(factText('custom', { a: 1 }, 'en')).toBe('{"a":1}');
  });
});

describe('shapeSettingFacts', () => {
  const neutral = {
    preset: 'game',
    texture_size: 2048,
    smoothing: 0,
    sharpness: 0,
    crisp_metal: false
  };

  it('omits neutral settings and tolerates older results', () => {
    expect(shapeSettingFacts('shape.export', neutral, {})).toEqual([]);
    expect(shapeSettingFacts('shape.generate', { preset: 'all_round' }, {})).toEqual([]);
    expect(shapeSettingFacts('shape.export', undefined, {})).toEqual([]);
  });

  it('shows the texture size when it was explicitly set or differs from the preset', () => {
    expect(shapeSettingFacts('shape.export', neutral, { texture_size: 2048 })).toEqual([
      ['texture_size', 2048]
    ]);
    expect(shapeSettingFacts('shape.generate', { ...neutral, texture_size: 1024 }, {})).toEqual([
      ['texture_size', 1024]
    ]);
    expect(shapeSettingFacts('shape.export', { texture_size: 2048 }, { preset: 'game' })).toEqual(
      []
    );
  });

  it('lists modified settings on the identity card and keeps other facts', () => {
    const metadata = {
      ...neutral,
      face_count: 60000,
      smoothing: 8,
      sharpness: 0.25,
      crisp_metal: true
    };
    expect(shapeSettingFacts('shape.export', metadata, {})).toEqual([
      ['smoothing', 8],
      ['sharpness', 0.25],
      ['crisp_metal', true]
    ]);
    expect(shownFacts(metadata, 'shape.export')).toEqual([
      ['preset', 'game'],
      ['face_count', 60000]
    ]);
    expect(shapeSettingFacts('assembly.merge', metadata, {})).toEqual([]);
    expect(shownFacts({ texture_size: 2048 }, 'assembly.merge')).toEqual([['texture_size', 2048]]);
  });
});
