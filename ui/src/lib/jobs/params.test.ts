import { describe, expect, it } from 'vitest';
import {
  EMPTY_ANIMATION_DRAFT,
  EMPTY_DRAFT,
  MAX_BATCH,
  MAX_SEED,
  animationDraftOf,
  animationParams,
  draftOf,
  exportParams,
  batchCount,
  imageBatch,
  imageParams,
  isHeavyForRig,
  isOpenForRig,
  otherPreset,
  parseSeed,
  repaintParams,
  repaintViewSize,
  repaintViewSizes,
  repaintsMaterials,
  reviewLanguage,
  rigParams,
  shapeParams
} from './params';

describe('reviewLanguage', () => {
  const schema = { properties: { language: { enum: ['en', 'fr'], default: 'en' } } };

  it('uses the language or regional base when offered by the worker', () => {
    expect(reviewLanguage('fr', schema)).toBe('fr');
    expect(reviewLanguage('fr-CA', schema)).toBe('fr');
  });

  it('uses the worker default for a UI language the worker cannot write', () => {
    expect(reviewLanguage('de', schema)).toBe('en');
  });
});

describe('batchCount', () => {
  it('reads a whole number of images from 1 to the ceiling', () => {
    expect(batchCount(' 3 ')).toBe(3);
    expect(batchCount(String(MAX_BATCH))).toBe(MAX_BATCH);
  });

  it('refuses what is not a whole number in range', () => {
    for (const text of ['', '0', String(MAX_BATCH + 1), '2.5', '-1', 'two'])
      expect(batchCount(text)).toBe('invalid');
  });
});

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

describe('rigParams', () => {
  it('names the model file and the number of tries', () => {
    expect(rigParams('jobs/1/model.glb', 2)).toEqual({
      source_model: 'jobs/1/model.glb',
      tries: 2
    });
  });
});

describe('animationParams', () => {
  it('trims the prompt and leaves `download` out', () => {
    const params = animationParams('jobs/2/rig.glb', '  walks forward  ', 2, true);
    expect(params).toEqual({
      rig: 'jobs/2/rig.glb',
      prompt: 'walks forward',
      tries: 2,
      loop: true
    });
    expect('download' in params).toBe(false);
  });

  it('never sends `download` as false', () => {
    expect('download' in animationParams('r', 'p', 1, false, false)).toBe(false);
  });

  it('sends `download` once the user agreed', () => {
    expect(animationParams('r', 'p', 1, false, true)).toEqual({
      rig: 'r',
      prompt: 'p',
      tries: 1,
      loop: false,
      download: true
    });
  });
});

describe('animationDraftOf', () => {
  it('reads the form that would make a clip again', () => {
    const params = animationParams('r', 'waves', 4, true);
    expect(animationDraftOf(params)).toEqual({ prompt: 'waves', tries: 4, loop: true });
  });

  it('falls back on the defaults for anything the form does not offer', () => {
    expect(animationDraftOf({ prompt: 'x', tries: 3, loop: 'yes' })).toEqual({
      prompt: 'x',
      tries: 1,
      loop: false
    });
    expect(animationDraftOf(null)).toEqual(EMPTY_ANIMATION_DRAFT);
  });
});

describe('isOpenForRig', () => {
  it('is true when the model reports an open edge, false when closed or unknown', () => {
    expect(isOpenForRig(84)).toBe(true);
    expect(isOpenForRig(0)).toBe(false);
    expect(isOpenForRig(undefined)).toBe(false);
  });
});

describe('isHeavyForRig', () => {
  it('is true above the 60,000 faces of the game preset only', () => {
    expect(isHeavyForRig(60000)).toBe(false);
    expect(isHeavyForRig(60001)).toBe(true);
  });

  it('is false when the count is unknown', () => {
    expect(isHeavyForRig(undefined)).toBe(false);
    expect(isHeavyForRig('many')).toBe(false);
  });
});

describe('repaintParams', () => {
  it('names the model before the picture, so the version descends from the model', () => {
    const params = repaintParams('jobs/m/model.glb', 'jobs/p/image.png', false, false);
    expect(params).toEqual({
      source_model: 'jobs/m/model.glb',
      source_picture: 'jobs/p/image.png',
      materials: false,
      reproject: false
    });
    expect(Object.keys(params).indexOf('source_model')).toBeLessThan(
      Object.keys(params).indexOf('source_picture')
    );
  });

  it('asks for the picture on top only when the switch says so', () => {
    expect(repaintParams('m.glb', 'p.png', true, true)).toMatchObject({ reproject: true });
  });

  it('asks for a view size only when one is given', () => {
    expect(repaintParams('m.glb', 'p.png', true, false)).not.toHaveProperty('view_size');
    expect(repaintParams('m.glb', 'p.png', true, false, 1536)).toMatchObject({ view_size: 1536 });
  });
});

describe('repaintViewSize', () => {
  it('lists the sizes of each painter, its usual one first, and none for an unknown one', () => {
    expect(repaintViewSizes('ultratex')).toEqual([1024, 1536, 2048]);
    expect(repaintViewSizes('mv-adapter')).toEqual([768, 1024]);
    expect(repaintViewSizes('another')).toEqual([]);
    expect(repaintViewSizes(undefined)).toEqual([]);
  });

  it('asks for a larger size the painter offers, and leaves its usual one unsaid', () => {
    expect(repaintViewSize('ultratex', 2048)).toBe(2048);
    expect(repaintViewSize('mv-adapter', 1024)).toBe(1024);
    expect(repaintViewSize('ultratex', 1024)).toBeUndefined();
    expect(repaintViewSize('ultratex', undefined)).toBeUndefined();
  });

  it('drops a size kept from another painter', () => {
    expect(repaintViewSize('mv-adapter', 2048)).toBeUndefined();
    expect(repaintViewSize(undefined, 1536)).toBeUndefined();
  });
});

describe('repaintsMaterials', () => {
  it('offers metal and roughness with UltraTex, and before the model is known', () => {
    expect(repaintsMaterials('ultratex')).toBe(true);
    expect(repaintsMaterials(undefined)).toBe(true);
  });

  it('does not with MV-Adapter, which paints the colours only', () => {
    expect(repaintsMaterials('mv-adapter')).toBe(false);
  });
});
