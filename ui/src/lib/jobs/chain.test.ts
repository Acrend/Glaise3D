import { describe, expect, it } from 'vitest';
import {
  afterModel,
  MAX_CUSTOM_CLIPS,
  clipSteps,
  customClipsOf,
  headSteps,
  planSummary,
  rigStep,
  shapeStep,
  usualClip
} from './chain';
import { DEFAULT_MODEL_OPTIONS, withProjection } from './model-settings';

describe('the usual clips', () => {
  it('uses the trained captions in order, preserving tries and each loop choice', () => {
    expect(clipSteps(4)).toEqual(
      [
        ['An object idles in place.', true],
        ['An object walks forward.', true],
        ['An object runs forward.', true],
        ['An object jumps in place.', false],
        ['An object attacks forward.', false]
      ].map(([prompt, loop]) => ({
        task: 'animation.generate',
        params: { prompt, loop, tries: 4 },
        param: 'rig',
        role: 'rig'
      }))
    );
    expect(usualClip('An object runs forward.')?.key).toBe('run');
    expect(usualClip('Runs forward')).toBeUndefined();
  });
});

describe('the custom clips', () => {
  it('follows the usual clips with the written movements, trimmed, and skips blank fields', () => {
    const custom = [
      { prompt: '  An object waves its hand. ', loop: false },
      { prompt: '   ', loop: true },
      { prompt: 'An object dances.', loop: true }
    ];
    expect(clipSteps(2, false, custom)).toEqual(
      [
        ['An object waves its hand.', false],
        ['An object dances.', true]
      ].map(([prompt, loop]) => ({
        task: 'animation.generate',
        params: { prompt, loop, tries: 2 },
        param: 'rig',
        role: 'rig'
      }))
    );
    const both = clipSteps(1, true, custom);
    expect(both).toHaveLength(7);
    expect(both[5]?.params.prompt).toBe('An object waves its hand.');
    expect(planSummary(rigStep(1, both))).toEqual({ models: 0, repaints: 0, rigs: 1, clips: 7 });
  });

  it('reads a saved list back, dropping what is not a movement', () => {
    expect(customClipsOf('dance')).toEqual([]);
    expect(
      customClipsOf([{ prompt: 'jumps', loop: true }, { loop: true }, null, { prompt: 'x' }])
    ).toEqual([
      { prompt: 'jumps', loop: true },
      { prompt: 'x', loop: false }
    ]);
    const many = Array.from({ length: MAX_CUSTOM_CLIPS + 3 }, () => ({ prompt: 'a', loop: false }));
    expect(customClipsOf(many)).toHaveLength(MAX_CUSTOM_CLIPS);
  });
});

describe('chain steps', () => {
  it('takes each file from its parent and forces the export preset for rigs', () => {
    const rig = rigStep(2, clipSteps(4));
    expect(rig).toEqual([
      {
        task: 'rig.generate',
        params: { tries: 2 },
        param: 'source_model',
        role: 'model',
        then: clipSteps(4)
      }
    ]);
    const plan = shapeStep(1024, 'all_round', rig);
    expect(plan).toEqual([
      {
        task: 'shape.generate',
        params: { resolution: 1024, preset: 'game' },
        param: 'image',
        role: 'image',
        then: rig
      }
    ]);
    expect(planSummary(plan)).toEqual({ models: 1, repaints: 0, rigs: 1, clips: 5 });
  });

  it('leaves unrequested steps out and keeps the selected preset without a rig', () => {
    expect(shapeStep(512, 'all_round')).toEqual([
      {
        task: 'shape.generate',
        params: { resolution: 512, preset: 'all_round' },
        param: 'image',
        role: 'image'
      }
    ]);
    expect(rigStep(3, clipSteps(4, false))).toEqual([
      { task: 'rig.generate', params: { tries: 3 }, param: 'source_model', role: 'model' }
    ]);
    expect(planSummary()).toEqual({ models: 0, repaints: 0, rigs: 0, clips: 0 });
  });

  it('follows a model with its 3D repaint, given its model and cut-out, then rigs the repaint', () => {
    const rig = rigStep(1);
    expect(afterModel(DEFAULT_MODEL_OPTIONS, rig)).toBe(rig);

    const painted = { ...withProjection(DEFAULT_MODEL_OPTIONS, '3d'), repaintOnTop: true };
    const plan = shapeStep(1024, 'all_round', afterModel(painted, rig));
    expect(plan[0]?.params.preset).toBe('game');
    expect(plan[0]?.then).toEqual([
      {
        task: 'shape.repaint',
        params: { materials: true, reproject: true },
        param: 'source_model',
        role: 'model',
        files: [{ param: 'source_picture', role: 'cut_out' }],
        then: rig
      }
    ]);
    expect(planSummary(plan)).toEqual({ models: 1, repaints: 1, rigs: 1, clips: 0 });
    expect(afterModel(painted)[0]).not.toHaveProperty('then');
    // Without a rig after it, the repaint keeps the preset chosen for the model.
    expect(shapeStep(1024, 'all_round', afterModel(painted))[0]?.params.preset).toBe('all_round');
  });
});

describe('the projection onto the head only', () => {
  it('passes the bundle from job to job and ends with the steps that follow the model', () => {
    const rig = rigStep(1);
    expect(headSteps(rig)).toEqual([
      {
        task: 'shape.head_cut',
        params: {},
        param: 'source_model',
        role: 'model',
        then: [
          {
            task: 'image.head',
            params: {},
            param: 'head',
            role: 'head',
            then: [
              { task: 'shape.head_project', params: {}, param: 'head', role: 'head', then: rig }
            ]
          }
        ]
      }
    ]);
    expect(JSON.stringify(headSteps())).not.toContain('rig.generate');
    expect(headSteps([], 0.96)[0]?.then?.[0]?.params).toEqual({ strength: 0.96 });
    const plan = shapeStep(1024, 'all_round', headSteps(rig));
    expect(planSummary(plan)).toEqual({ models: 1, repaints: 0, rigs: 1, clips: 0 });
    // The rig is found under the head's jobs: the model takes the preset a rig needs.
    expect(plan[0]?.params.preset).toBe('game');
    expect(shapeStep(1024, 'all_round', headSteps())[0]?.params.preset).toBe('all_round');
  });
});
