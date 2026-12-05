import { describe, expect, it } from 'vitest';
import { imageParams, parseSeed, shapeParams } from './params';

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
