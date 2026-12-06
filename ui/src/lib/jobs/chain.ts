import type { Step } from '../api/types';
import {
  ANIMATION_TASK,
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

export function clipSteps(tries: number): Step[] {
  return USUAL_CLIPS.map(({ prompt, loop }) => {
    const { rig: _rig, ...params } = animationParams('', prompt, tries, loop);
    return { task: ANIMATION_TASK, params, param: 'rig', role: 'rig' };
  });
}

export function rigStep(tries: number, withClips: boolean, clipTries: number): Step[] {
  const { source_model: _source, ...params } = rigParams('', tries);
  return [
    {
      task: RIG_TASK,
      params,
      param: 'source_model',
      role: 'model',
      ...(withClips && { then: clipSteps(clipTries) })
    }
  ];
}

export function shapeStep(
  resolution: Resolution,
  preset: Preset,
  rig: Step[] = [],
  options: Record<string, unknown> = {}
): Step[] {
  const { image: _image, ...params } = shapeParams('', resolution, rig.length ? 'game' : preset);
  return [
    {
      task: SHAPE_TASK,
      params: { ...params, ...options },
      param: 'image',
      role: 'image',
      ...(rig.length > 0 && { then: rig })
    }
  ];
}

export function planSummary(steps: readonly Step[] = []) {
  const counts = { models: 0, rigs: 0, clips: 0 };

  function count(branch: readonly Step[]) {
    for (const step of branch) {
      if (step.task === SHAPE_TASK) counts.models += 1;
      if (step.task === RIG_TASK) counts.rigs += 1;
      if (step.task === ANIMATION_TASK) counts.clips += 1;
      if (step.then) count(step.then);
    }
  }

  count(steps);
  return counts;
}
