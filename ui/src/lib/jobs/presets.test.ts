import { describe, expect, it } from 'vitest';
import { DEFAULT_MODEL_OPTIONS } from './model-settings';
import {
  BUILT_IN_MODEL_PRESETS,
  type BuiltInModelPreset,
  FACE_LEVELS,
  addPreset,
  applyModelPreset,
  careOf,
  careSteps,
  cleanName,
  faceLevelOf,
  faceLevelsWithin,
  matchesModelPreset,
  modelPresetOf,
  parseModelPreset,
  parsePresets,
  parsePromptPreset,
  removePreset,
  renamePreset
} from './presets';

describe('own presets', () => {
  it('adds a preset after the ones already there, under a tidy name', () => {
    const list = addPreset([], '  My   robot ', 'a robot', 'a');
    expect(list).toEqual([{ id: 'a', name: 'My robot', value: 'a robot' }]);
    expect(addPreset(list, 'Second', 'b', 'b').map((item) => item.id)).toEqual(['a', 'b']);
  });

  it('refuses an empty name and numbers a name already taken', () => {
    expect(addPreset([], '   ', 'x', 'a')).toEqual([]);
    const list = addPreset(addPreset([], 'Robot', 'x', 'a'), 'Robot', 'y', 'b');
    expect(list.map((item) => item.name)).toEqual(['Robot', 'Robot 2']);
  });

  it('renames one preset and keeps the others, even to its own name', () => {
    const list = addPreset(addPreset([], 'One', 'x', 'a'), 'Two', 'y', 'b');
    expect(renamePreset(list, 'b', 'Three').map((item) => item.name)).toEqual(['One', 'Three']);
    expect(renamePreset(list, 'b', 'Two').map((item) => item.name)).toEqual(['One', 'Two']);
    expect(renamePreset(list, 'b', 'One').map((item) => item.name)).toEqual(['One', 'One 2']);
    expect(renamePreset(list, 'b', '  ')).toEqual(list);
  });

  it('deletes by id', () => {
    const list = addPreset(addPreset([], 'One', 'x', 'a'), 'Two', 'y', 'b');
    expect(removePreset(list, 'a').map((item) => item.id)).toEqual(['b']);
  });

  it('limits the length of a name', () => {
    expect(cleanName('x'.repeat(100))).toHaveLength(40);
  });

  it('drops what the browser kept in a wrong shape', () => {
    const raw = [
      { id: 'a', name: 'Good', value: 'a robot' },
      { id: 'b', name: '', value: 'no name' },
      { id: 'c', name: 'No value', value: 3 },
      { name: 'No id', value: 'x' },
      null
    ];
    expect(parsePresets(raw, parsePromptPreset)).toEqual([
      { id: 'a', name: 'Good', value: 'a robot' }
    ]);
    expect(parsePresets({}, parsePromptPreset)).toEqual([]);
  });
});

describe('model presets', () => {
  const [allRound, game, rig] = BUILT_IN_MODEL_PRESETS as [
    BuiltInModelPreset,
    BuiltInModelPreset,
    BuiltInModelPreset
  ];

  it('give the numbers of the prototype', () => {
    expect([allRound, game, rig].map((item) => [item.value.faces, item.value.textureSize])).toEqual(
      [
        [500000, 4096],
        [60000, 2048],
        [50000, 2048]
      ]
    );
  });

  it('are recognised in the form they set, and only there', () => {
    const options = applyModelPreset(rig.value, DEFAULT_MODEL_OPTIONS);
    expect(options).toMatchObject({
      count: 'custom',
      faces: 50000,
      textureSize: undefined,
      closeOpenings: true
    });
    expect(matchesModelPreset(rig.value, 'game', 1024, options)).toBe(true);
    expect(matchesModelPreset(game.value, 'game', 1024, options)).toBe(false);
    expect(matchesModelPreset(rig.value, 'game', 1024, { ...options, faces: 50001 })).toBe(false);
    expect(applyModelPreset(allRound.value, options).closeOpenings).toBe(false);
    expect(applyModelPreset(game.value, options).closeOpenings).toBe(false);
  });

  it('follow the export preset when their numbers are its own', () => {
    const options = applyModelPreset(game.value, { ...DEFAULT_MODEL_OPTIONS, count: 'custom' });
    expect(options.count).toBe('preset');
    expect(matchesModelPreset(game.value, 'game', undefined, options)).toBe(true);
    expect(matchesModelPreset(game.value, 'all_round', undefined, options)).toBe(false);
  });

  it('are saved from the form with the defaults spelled out, and read back', () => {
    const cleaning = { removeHiddenWalls: false, loosePieces: 0.005, closeOpenings: true };
    const options = { ...DEFAULT_MODEL_OPTIONS, ...cleaning, smoothing: 5, geometrySteps: 25 };
    const saved = modelPresetOf('game', 1536, options);
    expect(saved).toMatchObject({
      preset: 'game',
      faces: 60000,
      textureSize: 2048,
      resolution: 1536,
      smoothing: 5,
      ...cleaning,
      geometrySteps: 25,
      geometryGuidance: null
    });
    const read = parseModelPreset(JSON.parse(JSON.stringify(saved)));
    expect(read).toEqual(saved);
    expect(matchesModelPreset(saved, 'game', 1536, options)).toBe(true);
    expect(matchesModelPreset(saved, 'game', 1024, options)).toBe(false);
    const again = applyModelPreset(saved, DEFAULT_MODEL_OPTIONS);
    expect(again).toMatchObject({
      ...cleaning,
      smoothing: 5,
      geometrySteps: 25,
      geometryGuidance: undefined
    });
  });

  it('ignores malformed optional cleaning settings in a saved preset', () => {
    const older = { preset: 'game', faces: 60000, textureSize: 2048 };
    expect(parseModelPreset(older)).toEqual(older);
    expect(
      parseModelPreset({
        ...older,
        removeHiddenWalls: 'false',
        loosePieces: '0.001',
        closeOpenings: null
      })
    ).toEqual(older);
  });

  it('ignore the resolution in a form that has none', () => {
    const saved = modelPresetOf('game', 1536, DEFAULT_MODEL_OPTIONS);
    expect(matchesModelPreset(saved, 'game', undefined, DEFAULT_MODEL_OPTIONS)).toBe(true);
  });

  it('refuse a stored value without a preset or numbers', () => {
    expect(parseModelPreset({ preset: 'other', faces: 1, textureSize: 1 })).toBeUndefined();
    expect(parseModelPreset({ preset: 'game', faces: 'many', textureSize: 1 })).toBeUndefined();
    expect(parseModelPreset(null)).toBeUndefined();
  });
});

describe('face levels', () => {
  it('go up to four million, the most the shape worker accepts', () => {
    expect(FACE_LEVELS.map((level) => level.faces)).toEqual([
      50000, 60000, 500000, 1000000, 2000000, 4000000
    ]);
  });

  it('offer only what the task accepts', () => {
    expect(faceLevelsWithin({ min: 2000, max: 500000 }).map((level) => level.id)).toEqual([
      'rig',
      'game',
      'all_round'
    ]);
  });

  it('name a count, and say nothing of a count that is no level', () => {
    expect(faceLevelOf(60000)?.id).toBe('game');
    expect(faceLevelOf(61000)).toBeUndefined();
  });
});

describe('care', () => {
  it('treats an empty number of steps as the standard care', () => {
    expect(careOf(undefined)?.id).toBe('standard');
    expect(careOf(12)?.id).toBe('standard');
    expect(careOf(25)?.id).toBe('thorough');
    expect(careOf(18)).toBeUndefined();
  });

  it('leaves the standard steps to the worker', () => {
    expect(careSteps({ id: 'standard', steps: 12 })).toBeUndefined();
    expect(careSteps({ id: 'thorough', steps: 25 })).toBe(25);
  });
});
