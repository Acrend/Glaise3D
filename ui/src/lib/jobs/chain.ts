import type { Step } from '../api/types';
import type { ModelOptions } from './model-settings';
import {
  ANIMATION_TASK,
  HEAD_CUT_TASK,
  HEAD_IMAGE_TASK,
  HEAD_PROJECT_TASK,
  REPAINT_TASK,
  RIG_TASK,
  SHAPE_TASK,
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
 * image model the user chose, like any picture.
 */
export function headSteps(after: Step[] = [], strength?: number): Step[] {
  const project: Step = {
    task: HEAD_PROJECT_TASK,
    params: {},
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
 * What follows a new model: its 3D repaint when the projection asks for one, then `then` on the
 * repainted model. The repaint is given the model and the cut-out picture of the job before it,
 * which a generation and an export both write.
 */
export function afterModel(options: ModelOptions, then: Step[] = []): Step[] {
  if (!options.repaint) return then;
  return [
    {
      task: REPAINT_TASK,
      params: { materials: options.repaintMaterials, reproject: options.repaintOnTop },
      param: 'source_model',
      role: 'model',
      files: [{ param: 'source_picture', role: 'cut_out' }],
      ...(then.length > 0 && { then })
    }
  ];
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

export function planSummary(steps: readonly Step[] = []) {
  const counts = { models: 0, repaints: 0, rigs: 0, clips: 0 };

  function count(branch: readonly Step[]) {
    for (const step of branch) {
      if (step.task === SHAPE_TASK) counts.models += 1;
      if (step.task === REPAINT_TASK) counts.repaints += 1;
      if (step.task === RIG_TASK) counts.rigs += 1;
      if (step.task === ANIMATION_TASK) counts.clips += 1;
      if (step.then) count(step.then);
    }
  }

  count(steps);
  return counts;
}
