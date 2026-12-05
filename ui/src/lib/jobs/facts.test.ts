import { describe, expect, it } from 'vitest';
import { factText, shownFacts } from './facts';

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
