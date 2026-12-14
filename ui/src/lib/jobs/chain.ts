import type { Step } from '../api/types';
import type { ModelOptions } from './model-settings';
import { tickedSteps } from './post-process';
import {
  ANIMATION_TASK,
  HEAD_CUT_TASK,
  HEAD_IMAGE_TASK,
  HEAD_PROJECT_TASK,
  PROJECT_TASK,
  REPAINT_TASK,
  RIG_TASK,
  SHAPE_TASK,
  TOPOLOGY_BUILD_TASK,
  TOPOLOGY_IMAGE_TASK,
  animationParams,
  rigParams,
  shapeParams,
  type Preset,
  type Resolution
} from './params';

export const USUAL_CLIPS = [
  { key: 'idle', prompt: 'An object idles in place.', loop: true },
  { key: 'walk', prompt: 'An object walks forward.', loop: true },
  { key: 'run', prompt: 'An object runs forward.', loop: true },
  { key: 'jump', prompt: 'An object jumps in place.', loop: false },
  { key: 'attack', prompt: 'An object attacks forward.', loop: false }
] as const;

export function usualClip(prompt: string) {
  return USUAL_CLIPS.find((clip) => clip.prompt === prompt);
}

/** A movement the user wrote: one clip of the animation worker, asked with its own sentence. */
export interface CustomClip {
  prompt: string;
  loop: boolean;
}

/** How many custom clips one list holds: each is a job of its own, minutes on the GPU. */
export const MAX_CUSTOM_CLIPS = 10;

export const EMPTY_CUSTOM_CLIP: CustomClip = { prompt: '', loop: false };

/** The custom clips worth asking for: a blank line is a field not filled yet, not a clip. */
export function writtenClips(list: readonly CustomClip[]): CustomClip[] {
  return list.filter((clip) => clip.prompt.trim() !== '');
}

/** A saved list read back: anything but a list of movements is dropped. */
export function customClipsOf(saved: unknown): CustomClip[] {
  if (!Array.isArray(saved)) return [];
  return saved
    .filter((clip): clip is { prompt: string; loop?: unknown } => typeof clip?.prompt === 'string')
    .map((clip) => ({ prompt: clip.prompt, loop: clip.loop === true }))
    .slice(0, MAX_CUSTOM_CLIPS);
}

/** The clips that follow a rig: the usual ones when asked, then the written custom ones. */
export function clipSteps(tries: number, usual = true, custom: readonly CustomClip[] = []): Step[] {
  const clips = [...(usual ? USUAL_CLIPS : []), ...writtenClips(custom)];
  return clips.map(({ prompt, loop }) => {
    const { rig: _rig, ...params } = animationParams('', prompt, tries, loop);
    return { task: ANIMATION_TASK, params, param: 'rig', role: 'rig' };
  });
}

/** A rig, followed by `clips` (from `clipSteps`) on the rig it makes. */
export function rigStep(tries: number, clips: Step[] = []): Step[] {
  const { source_model: _source, ...params } = rigParams('', tries);
  return [
    {
      task: RIG_TASK,
      params,
      param: 'source_model',
      role: 'model',
      ...(clips.length > 0 && { then: clips })
    }
  ];
}

/**
 * The three jobs that lay the picture onto the head only (ADR 0055), then `after` on the model
 * they end with. Each passes the next its `head.json` bundle; the redrawing of the head takes the
 * image model the user chose, like any picture. The eyelids are smoothed unless `smoothEyes` is
 * false (ADR 0062): only the refusal is sent, so a worker older than the switch takes the rest.
 */
export function headSteps(after: Step[] = [], strength?: number, smoothEyes = true): Step[] {
  const project: Step = {
    task: HEAD_PROJECT_TASK,
    params: smoothEyes ? {} : { smooth_eyes: false },
    param: 'head',
    role: 'head',
    ...(after.length > 0 && { then: after })
  };
  const redraw: Step = {
    task: HEAD_IMAGE_TASK,
    params: strength === undefined ? {} : { strength },
    param: 'head',
    role: 'head',
    then: [project]
  };
  return [
    { task: HEAD_CUT_TASK, params: {}, param: 'source_model', role: 'model', then: [redraw] }
  ];
}

/**
 * What follows the preparation of a head topology study: the drawings over its renders, then the
 * build of the quad mesh. Each is given the `topology.json` bundle of the job before; the drawings
 * take the image model the user chose, like any picture.
 */
export function topologySteps(): Step[] {
  const build: Step = {
    task: TOPOLOGY_BUILD_TASK,
    params: {},
    param: 'topology',
    role: 'topology'
  };
  return [
    { task: TOPOLOGY_IMAGE_TASK, params: {}, param: 'topology', role: 'topology', then: [build] }
  ];
}

/**
 * A job that writes the model of the job before it again with other textures, then `after` on
 * the model it writes. It is given that model and the cut-out picture beside it, which every job
 * that writes a model hands on (ADR 0060).
 */
function retextureStep(task: string, params: Step['params'], after: Step[]): Step {
  return {
    task,
    params,
    param: 'source_model',
    role: 'model',
    files: [{ param: 'source_picture', role: 'cut_out' }],
    ...(after.length > 0 && { then: after })
  };
}

/**
 * What follows a new model: the post-process steps ticked in `options`, in their order, then
 * `then` on the model of the last one (ADR 0060). Each step starts from the model of the step
 * before it and is kept as a version.
 *
 * A 2D projection ticked first is not here: the generation does it while it bakes
 * (`modelOptionsParams`). The repaint paints and nothing else: the picture on top of it is the
 * 2D projection ticked after it.
 */
export function afterModel(options: ModelOptions, then: Step[] = []): Step[] {
  const steps = tickedSteps(options.post);
  const jobs = steps[0] === '2d' ? steps.slice(1) : steps;
  return jobs.reduceRight((after, step) => {
    if (step === 'head') return headSteps(after, options.headStrength, options.smoothEyes);
    if (step === '2d') return [retextureStep(PROJECT_TASK, {}, after)];
    const params = {
      materials: options.repaintMaterials,
      reproject: false,
      ...(options.repaintViewSize !== undefined && { view_size: options.repaintViewSize })
    };
    return [retextureStep(REPAINT_TASK, params, after)];
  }, then);
}

/** Whether a rig is asked for anywhere in `steps`. */
function rigsIn(steps: readonly Step[]): boolean {
  return steps.some((step) => step.task === RIG_TASK || rigsIn(step.then ?? []));
}

export function shapeStep(
  resolution: Resolution,
  preset: Preset,
  then: Step[] = [],
  options: Record<string, unknown> = {}
): Step[] {
  const { image: _image, ...params } = shapeParams('', resolution, rigsIn(then) ? 'game' : preset);
  return [
    {
      task: SHAPE_TASK,
      params: { ...params, ...options },
      param: 'image',
      role: 'image',
      ...(then.length > 0 && { then })
    }
  ];
}

/** What a plan makes, as a person counts it: the three jobs of a head are one redrawn head. */
export type PlanKind = 'model' | 'projection' | 'head' | 'repaint' | 'rig' | 'clip' | 'study';

const PLAN_KINDS: Readonly<Record<string, PlanKind>> = {
  [SHAPE_TASK]: 'model',
  [PROJECT_TASK]: 'projection',
  [HEAD_PROJECT_TASK]: 'head',
  [REPAINT_TASK]: 'repaint',
  [RIG_TASK]: 'rig',
  [ANIMATION_TASK]: 'clip',
  [TOPOLOGY_BUILD_TASK]: 'study'
};

/** How many of each kind a plan makes, in the order the plan first reaches each kind. */
export function planSummary(steps: readonly Step[] = []): { kind: PlanKind; count: number }[] {
  const counts = new Map<PlanKind, number>();

  function count(branch: readonly Step[]) {
    for (const step of branch) {
      const kind = PLAN_KINDS[step.task];
      // The head is counted where its jobs start, so that it keeps its place in the order.
      const reached = step.task === HEAD_CUT_TASK ? 'head' : kind;
      if (reached && !counts.has(reached)) counts.set(reached, 0);
      if (kind) counts.set(kind, (counts.get(kind) ?? 0) + 1);
      if (step.then) count(step.then);
    }
  }

  count(steps);
  return [...counts].map(([kind, count]) => ({ kind, count }));
}
