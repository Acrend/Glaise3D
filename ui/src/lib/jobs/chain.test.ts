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
  topologySteps,
  usualClip
} from './chain';
import { DEFAULT_MODEL_OPTIONS } from './model-settings';
import { withPostProcessKey } from './post-process';

/** The options with the post-process steps of `key` ticked, in its order. */
const withSteps = (key: string) => ({
  ...DEFAULT_MODEL_OPTIONS,
  post: withPostProcessKey(DEFAULT_MODEL_OPTIONS.post, key)
});
/** The tasks of a chain, from the first job to the last, down its first branch. */
function tasksOf(steps: readonly { task: string; then?: unknown }[] | undefined): string[] {
  const [first] = steps ?? [];
  return first ? [first.task, ...tasksOf(first.then as never)] : [];
}

describe('the plan of a head topology study', () => {
  it('counts the study where its build is, after the preparation', () => {
    expect(planSummary(topologySteps())).toEqual([{ kind: 'study', count: 1 }]);
  });
});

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
    expect(planSummary(rigStep(1, both))).toEqual([
      { kind: 'rig', count: 1 },
      { kind: 'clip', count: 7 }
    ]);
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
    expect(planSummary(plan)).toEqual([
      { kind: 'model', count: 1 },
      { kind: 'rig', count: 1 },
      { kind: 'clip', count: 5 }
    ]);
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
    expect(planSummary()).toEqual([]);
  });

  it('follows a model with its 3D repaint, given its model and cut-out, then rigs the repaint', () => {
    const rig = rigStep(1);
    // The 2D projection alone is the generation's own: nothing follows the model for it.
    expect(afterModel(DEFAULT_MODEL_OPTIONS, rig)).toBe(rig);
    expect(afterModel(withSteps(''), rig)).toBe(rig);

    const painted = withSteps('3d');
    const plan = shapeStep(1024, 'all_round', afterModel(painted, rig));
    expect(plan[0]?.params.preset).toBe('game');
    expect(plan[0]?.then).toEqual([
      {
        task: 'shape.repaint',
        // The repaint paints and nothing else: the picture on top of it is a step of its own.
        params: { materials: true, reproject: false },
        param: 'source_model',
        role: 'model',
        files: [{ param: 'source_picture', role: 'cut_out' }],
        then: rig
      }
    ]);
    expect(planSummary(plan)).toEqual([
      { kind: 'model', count: 1 },
      { kind: 'repaint', count: 1 },
      { kind: 'rig', count: 1 }
    ]);
    expect(afterModel(painted)[0]).not.toHaveProperty('then');
    // Without a rig after it, the repaint keeps the preset chosen for the model.
    expect(shapeStep(1024, 'all_round', afterModel(painted))[0]?.params.preset).toBe('all_round');
    expect(afterModel({ ...painted, repaintMaterials: false })[0]?.params.materials).toBe(false);
    // The views are painted larger only when asked.
    expect(afterModel(painted)[0]?.params).not.toHaveProperty('view_size');
    expect(afterModel({ ...painted, repaintViewSize: 1536 })[0]?.params.view_size).toBe(1536);
  });
});

describe('the post-process steps in the order asked', () => {
  const rig = rigStep(1);
  const head = ['shape.head_cut', 'image.head', 'shape.head_project'];

  it('chains each step on the model of the step before it, and the rig on the last', () => {
    expect(tasksOf(afterModel(withSteps('3d,2d'), rig))).toEqual([
      'shape.repaint',
      'shape.project',
      'rig.generate'
    ]);
    expect(tasksOf(afterModel(withSteps('head,3d'), rig))).toEqual([
      ...head,
      'shape.repaint',
      'rig.generate'
    ]);
    expect(tasksOf(afterModel(withSteps('3d,head,2d')))).toEqual([
      'shape.repaint',
      ...head,
      'shape.project'
    ]);
  });

  it('leaves a 2D projection ticked first to the generation, and makes a job of a later one', () => {
    expect(tasksOf(afterModel(withSteps('2d,head,3d')))).toEqual([...head, 'shape.repaint']);
    expect(tasksOf(afterModel(withSteps('head,2d')))).toEqual([...head, 'shape.project']);
  });

  it('gives the projection the model and the cut-out of the job before it', () => {
    const [repaint] = afterModel(withSteps('3d,2d'), rig);
    expect(repaint?.then).toEqual([
      {
        task: 'shape.project',
        params: {},
        param: 'source_model',
        role: 'model',
        files: [{ param: 'source_picture', role: 'cut_out' }],
        then: rig
      }
    ]);
  });

  it('passes the strength of the head on, wherever the head is in the order', () => {
    const options = { ...withSteps('3d,head'), headStrength: 0.96 };
    const [repaint] = afterModel(options);
    expect(repaint?.then?.[0]?.then?.[0]).toMatchObject({
      task: 'image.head',
      params: { strength: 0.96 }
    });
  });

  it('asks for the eyelids kept as they are only when the switch is off', () => {
    const project = (steps: ReturnType<typeof afterModel>) => steps[0]?.then?.[0]?.then?.[0];
    expect(project(afterModel(withSteps('head')))?.params).toEqual({});
    const kept = project(afterModel({ ...withSteps('head'), smoothEyes: false }));
    expect(kept).toMatchObject({ task: 'shape.head_project', params: { smooth_eyes: false } });
  });

  it('is summed up in its order, the three jobs of a head counted as one', () => {
    const plan = shapeStep(1024, 'all_round', afterModel(withSteps('head,3d,2d'), rig));
    expect(planSummary(plan)).toEqual([
      { kind: 'model', count: 1 },
      { kind: 'head', count: 1 },
      { kind: 'repaint', count: 1 },
      { kind: 'projection', count: 1 },
      { kind: 'rig', count: 1 }
    ]);
    // The rig is found under every step: the model takes the preset a rig needs.
    expect(plan[0]?.params.preset).toBe('game');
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
    expect(planSummary(plan)).toEqual([
      { kind: 'model', count: 1 },
      { kind: 'head', count: 1 },
      { kind: 'rig', count: 1 }
    ]);
    // The rig is found under the head's jobs: the model takes the preset a rig needs.
    expect(plan[0]?.params.preset).toBe('game');
    expect(shapeStep(1024, 'all_round', headSteps())[0]?.params.preset).toBe('all_round');
  });
});
