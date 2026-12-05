import { describe, expect, it } from 'vitest';
import {
  EMPTY_DRAFT,
  MAX_SEED,
  draftOf,
  exportParams,
  imageBatch,
  imageParams,
  otherPreset,
  parseSeed,
  shapeParams
} from './params';

describe('imageBatch', () => {
  it('asks for one image like `imageParams`', () => {
    expect(imageBatch(' a teapot ', 'square', 7, 1)).toEqual([
      imageParams('a teapot', 'square', 7)
    ]);
  });

  it('gives the images of a batch the seeds that follow the first', () => {
    const seeds = imageBatch('a teapot', 'portrait', 7, 4).map((params) => params.seed);
    expect(seeds).toEqual([7, 8, 9, 10]);
  });

  it('wraps around the largest seed', () => {
    const seeds = imageBatch('a teapot', 'square', MAX_SEED, 2).map((params) => params.seed);
    expect(seeds).toEqual([MAX_SEED, 0]);
  });

  it('leaves every seed to chance when none is given', () => {
    const batch = imageBatch('a teapot', 'square', undefined, 2);
    expect(batch).toHaveLength(2);
    expect(batch.every((params) => !('seed' in params))).toBe(true);
  });
});

describe('draftOf', () => {
  it('reads the form that would make an image again', () => {
    const params = imageParams('a teapot', 'landscape');
    expect(draftOf(params, { seed: 42 })).toEqual({
      prompt: 'a teapot',
      size: 'landscape',
      seedText: '42'
    });
  });

  it('falls back on the seed that was asked for, then on none', () => {
    expect(draftOf(imageParams('a teapot', 'square', 5), {}).seedText).toBe('5');
    expect(draftOf(imageParams('a teapot', 'square'), undefined).seedText).toBe('');
  });

  it('keeps the default size for one the form does not offer', () => {
    expect(draftOf({ prompt: 'x', width: 640, height: 480 }, {}).size).toBe('square');
    expect(draftOf(null, null)).toEqual(EMPTY_DRAFT);
  });
});

describe('parseSeed', () => {
  it('treats an empty field as no seed', () => {
    expect(parseSeed('  ')).toEqual({});
  });

  it('reads a whole number', () => {
    expect(parseSeed(' 42 ')).toEqual({ seed: 42 });
    expect(parseSeed('0')).toEqual({ seed: 0 });
    expect(parseSeed('4294967295')).toEqual({ seed: 4294967295 });
  });

  it('rejects anything else, including seeds beyond 32 bits', () => {
    for (const text of ['4294967296', '9007199254740993']) expect(parseSeed(text)).toBe('invalid');
    for (const text of ['1.5', 'abc', '-3', '1e400']) expect(parseSeed(text)).toBe('invalid');
  });
});

describe('imageParams', () => {
  it('trims the prompt and spreads the size', () => {
    expect(imageParams('  a cat ', 'portrait')).toEqual({
      prompt: 'a cat',
      width: 832,
      height: 1216
    });
  });

  it('adds the seed only when there is one', () => {
    expect(imageParams('a cat', 'square', 7)).toMatchObject({ seed: 7 });
    expect(imageParams('a cat', 'square')).not.toHaveProperty('seed');
  });
});

describe('shapeParams', () => {
  it('names the source image, the resolution and the export preset', () => {
    expect(shapeParams('jobs/1/image.svg', 1024, 'game')).toEqual({
      image: 'jobs/1/image.svg',
      resolution: 1024,
      preset: 'game'
    });
  });
});

describe('exportParams', () => {
  it('names the latent and the export preset', () => {
    expect(exportParams('jobs/1/latent.json', 'game')).toEqual({
      latent: 'jobs/1/latent.json',
      preset: 'game'
    });
  });
});

describe('otherPreset', () => {
  it('suggests the preset the model was not made with', () => {
    expect(otherPreset('game')).toBe('all_round');
    expect(otherPreset('all_round')).toBe('game');
  });

  it('suggests the light preset when the used one is unknown', () => {
    expect(otherPreset(undefined)).toBe('game');
  });
});
