import { expect, it } from 'vitest';
import type { Job } from '../api/types';
import { derivedCreations, renewedSeed, viewSteps } from './derived-pictures';

it('chains each character view directly to the front image output', () => {
  expect(viewSteps(['back', 'right'], 't')).toEqual([
    { task: 'image.view', params: { pose: 't', view: 'back' }, param: 'image', role: 'image' },
    { task: 'image.view', params: { pose: 't', view: 'right' }, param: 'image', role: 'image' }
  ]);
});

it('groups only creations that came from the exact selected picture', () => {
  const first: Job = {
    id: 'edit',
    creation: 'edit',
    source: 'master',
    state: 'succeeded',
    created_at: 1,
    params: {},
    task: 'image.edit',
    worker: 'image'
  };
  const second = {
    ...first,
    id: 'model',
    parent: 'edit',
    source: undefined,
    created_at: 2,
    task: 'shape.generate'
  };
  const unrelated = { ...first, id: 'thing', creation: 'thing', source: 'different' };
  expect(derivedCreations([second, unrelated, first], 'master')).toEqual([
    { id: 'edit', jobs: [first, second], updated_at: 2 }
  ]);
});

it('uses a new 32-bit seed even if a redraw came up with the previous one', () => {
  expect(renewedSeed(4294967295, 4294967295)).toBe(0);
  expect(renewedSeed(5, 4)).toBe(4);
});
