import { describe, expect, it } from 'vitest';
import type { Job } from '../api/types';
import {
  ANIMATION_TASK,
  ASSEMBLY_MERGE_TASK,
  IMAGE_CHARACTER_TASK,
  IMAGE_VIEW_TASK,
  EXPORT_TASK,
  HEAD_CUT_TASK,
  HEAD_IMAGE_TASK,
  HEAD_PROJECT_TASK,
  IMAGE_TASK,
  IMPORT_TASK,
  MODEL_REVIEW_TASK,
  REPAINT_TASK,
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
    expect(stageLine(pictureReview, all).jobForTab('rig')).toBe(otherRig);
    expect(stageLine(unrelated, all).jobForTab('model')).toBeUndefined();
    expect(stageLine(unrelated, all).jobForTab('rig')).toBeUndefined();
  });

  it('opens the rig tab on a model that has no rig of its own, to rig it there', () => {
    expect(stageLine(chainedVersion, all).jobForTab('rig')).toBe(chainedVersion);
    expect(stageLine(rig, all).jobForTab('rig')).toBe(rig);
    const picture = job('30', IMAGE_TASK, undefined, 'image');
    const model = job('31', SHAPE_TASK, picture, 'model');
    expect(stageLine(picture, [picture, model]).jobForTab('rig')).toBe(model);
    expect(stageLine(model, [picture, model]).jobForTab('rig')).toBe(model);
    expect(stageLine(picture, [picture]).jobForTab('rig')).toBeUndefined();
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

it('keeps a character set and the assembled model on the correct tabs', () => {
  const front = job('15', IMAGE_CHARACTER_TASK, undefined, 'image');
  const back = job('16', IMAGE_VIEW_TASK, front, 'image');
  const base = job('17', SHAPE_TASK, front, 'model');
  const merged = job('18', ASSEMBLY_MERGE_TASK, front, 'model');
  const skeleton = job('19', RIG_TASK, merged, 'rig');
  const creation = [front, back, base, merged, skeleton];
  expect(stageLine(back, creation).picture).toBe(back);
  expect(stageLine(skeleton, creation).picture).toBe(front);
  expect(stageLine(base, creation).versions).toEqual([base, merged]);
  expect(stageLine(merged, creation).models).toEqual([base, merged]);
  expect(stageLine(merged, creation).rigs).toEqual([skeleton]);
  expect(stageLine(front, creation).jobForTab('model')).toBe(merged);
  expect(tabOf(merged)).toBe('model');
});

it('lists a repaint among the versions of its model, and builds rigs on it', () => {
  const picture = job('20', IMAGE_TASK, undefined, 'image');
  const shape = job('21', SHAPE_TASK, picture, 'model');
  const exported = job('22', EXPORT_TASK, shape, 'model');
  const repainted = job('23', REPAINT_TASK, exported, 'model');
  const skeleton = job('24', RIG_TASK, repainted, 'rig');
  const creation = [picture, shape, exported, repainted, skeleton];
  expect(tabOf(repainted)).toBe('model');
  expect(stageLine(repainted, creation).model).toBe(repainted);
  expect(stageLine(repainted, creation).versions).toEqual([shape, exported, repainted]);
  expect(stageLine(exported, creation).versions).toEqual([shape, exported, repainted]);
  expect(stageLine(repainted, creation).models).toEqual([shape, exported, repainted]);
  expect(stageLine(skeleton, creation).rigs).toEqual([skeleton]);
  expect(stageLine(skeleton, creation).jobForTab('model')).toBe(repainted);
  // The newest model of a creation is its repaint.
  expect(stageLine(picture, creation).jobForTab('model')).toBe(repainted);
});

it('lists the projection onto the head among the versions, not the steps that lead to it', () => {
  const picture = job('30', IMAGE_TASK, undefined, 'image');
  const shape = job('31', SHAPE_TASK, picture, 'model');
  const cut = job('32', HEAD_CUT_TASK, shape, 'head');
  const redrawn = job('33', HEAD_IMAGE_TASK, cut, 'head');
  const projected = job('34', HEAD_PROJECT_TASK, redrawn, 'model');
  const skeleton = job('35', RIG_TASK, projected, 'rig');
  const creation = [picture, shape, cut, redrawn, projected, skeleton];
  expect(tabOf(projected)).toBe('model');
  expect(stageLine(projected, creation).versions).toEqual([shape, projected]);
  expect(stageLine(picture, creation).jobForTab('model')).toBe(projected);
  expect(stageLine(picture, creation).picture).toBe(picture);
  expect(stageLine(skeleton, creation).jobForTab('model')).toBe(projected);
});
