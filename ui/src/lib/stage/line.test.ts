import { describe, expect, it } from 'vitest';
import type { Job } from '../api/types';
import {
  ANIMATION_TASK,
  EXPORT_TASK,
  IMAGE_TASK,
  IMPORT_TASK,
  MODEL_REVIEW_TASK,
  REVIEW_TASK,
  RIG_TASK,
  SHAPE_TASK
} from '../jobs/params';
import { stageLine, tabOf } from './line';

function job(id: string, task: string, parent?: Job, role?: string): Job {
  return {
    id,
    task,
    worker: 'demo',
    params: {},
    parent: parent?.id,
    creation: parent?.creation ?? id,
    created_at: Number(id),
    state: 'succeeded',
    result: {
      metadata: {},
      artefacts: role
        ? [
            {
              role,
              media_type: role === 'image' ? 'image/png' : 'model/gltf-binary',
              path: `${id}/${role}`,
              bytes: 42
            }
          ]
        : []
    }
  };
}

const image = job('1', IMAGE_TASK, undefined, 'image');
const variant = job('2', SHAPE_TASK, image, 'model');
const version = job('3', EXPORT_TASK, variant, 'model');
const chainedVersion = job('4', EXPORT_TASK, version, 'model');
const rig = job('5', RIG_TASK, version, 'rig');
const clip = job('6', ANIMATION_TASK, rig, 'animation');
const secondRig = job('7', RIG_TASK, version, 'rig');
const otherClip = job('8', ANIMATION_TASK, secondRig, 'animation');
const otherVariant = job('9', SHAPE_TASK, image, 'model');
const otherRig = job('10', RIG_TASK, otherVariant, 'rig');
const otherVersion = job('11', EXPORT_TASK, otherVariant, 'model');
const pictureReview = job('12', REVIEW_TASK, image);
const modelReview = job('13', MODEL_REVIEW_TASK, version);
const unrelated = job('14', IMPORT_TASK, undefined, 'image');
const all = [
  modelReview,
  image,
  otherRig,
  variant,
  rig,
  otherClip,
  otherVersion,
  clip,
  pictureReview,
  secondRig,
  chainedVersion,
  otherVariant,
  unrelated,
  version
];

describe('stage tabs and creation lines', () => {
  it('classifies results and reviews by what they show', () => {
    expect(
      [image, unrelated, pictureReview, variant, version, modelReview, rig, clip].map(tabOf)
    ).toEqual(['image', 'image', 'image', 'model', 'model', 'model', 'rig', 'rig']);
  });

  it('returns to the ancestor that a rig, clip, or review was made from', () => {
    expect(stageLine(clip, all).jobForTab('model')).toBe(version);
    expect(stageLine(clip, all).jobForTab('image')).toBe(image);
    expect(stageLine(modelReview, all).jobForTab('model')).toBe(version);
    expect(stageLine(pictureReview, all).jobForTab('image')).toBe(image);
  });

  it('uses the latest descendant first, with a creation-wide fallback and empty tabs', () => {
    expect(stageLine(image, all).jobForTab('model')).toBe(otherVersion);
    expect(stageLine(version, all).jobForTab('rig')).toBe(otherClip);
    expect(stageLine(chainedVersion, all).jobForTab('rig')).toBe(otherRig);
    expect(stageLine(unrelated, all).jobForTab('model')).toBeUndefined();
  });

  it('groups revisions of a variant, rigs for the exact version, and clips for the chosen rig', () => {
    const line = stageLine(clip, all);
    expect(line.variants).toEqual([variant, otherVariant]);
    expect(line.versions).toEqual([variant, version, chainedVersion]);
    expect(line.rigs).toEqual([rig, secondRig]);
    expect(line.rig).toBe(rig);
    expect(line.clips).toEqual([clip]);
    expect(stageLine(otherClip, all).clips).toEqual([otherClip]);
  });

  it('offers the tab for a job still in progress', () => {
    const queued: Job = { ...otherVariant, state: 'queued', result: null };
    expect(stageLine(image, [image, queued]).jobForTab('model')).toBe(queued);
  });
});
