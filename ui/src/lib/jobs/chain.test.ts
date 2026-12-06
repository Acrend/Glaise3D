import { describe, expect, it } from 'vitest';
import { clipSteps, planSummary, rigStep, shapeStep, usualClip } from './chain';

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

describe('chain steps', () => {
  it('takes each file from its parent and forces the export preset for rigs', () => {
    const rig = rigStep(2, true, 4);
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
    expect(planSummary(plan)).toEqual({ models: 1, rigs: 1, clips: 5 });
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
    expect(rigStep(3, false, 4)).toEqual([
      { task: 'rig.generate', params: { tries: 3 }, param: 'source_model', role: 'model' }
    ]);
    expect(planSummary()).toEqual({ models: 0, rigs: 0, clips: 0 });
  });
});
