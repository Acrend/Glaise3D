import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Job } from '../api/types';
import type { ReadyPiece } from '../assembly/pieces';
import { placements } from './placements.svelte';

const piece = (id: string, role: 'head' | 'body'): ReadyPiece => ({
  picture: {
    id,
    creation: id,
    created_at: 1,
    state: 'succeeded',
    task: 'image.piece',
    params: {},
    worker: 'image'
  },
  role,
  model: `${id}/model.glb`,
  designation: role
});

const inputs = [piece('head', 'head'), piece('body', 'body')];
const transform = { position: [0, 0, 0], rotation: [0, 0, 0], scale: 1, mirror: false };

const placeJob = (id: string, state: Job['state']): Job => ({
  id,
  creation: 'master',
  created_at: 2,
  state,
  task: 'assembly.place',
  params: {},
  worker: 'assembly',
  ...(state === 'succeeded' && {
    result: {
      artefacts: [{ role: 'placement', path: `${id}/placement.json`, media_type: '', bytes: 1 }],
      metadata: {}
    }
  })
});

function serve(body: unknown) {
  const fetch = vi.fn(async () => new Response(JSON.stringify(body)));
  vi.stubGlobal('fetch', fetch);
  return fetch;
}

afterEach(() => vi.unstubAllGlobals());

const both = {
  pieces: [
    { id: 'head', ...transform },
    { id: 'body', ...transform }
  ]
};

function start(master: string, job: string) {
  expect(placements.send(master, inputs)).toBe(true);
  placements.sent(master, job);
}

describe('placements', () => {
  it('keep the result of a placement that ended while no card was shown', async () => {
    start('m1', 'p1');
    // The card is gone; a card shown later sees the job ended and reads it.
    serve(both);
    expect(placements.busy('m1')).toBe(true);
    await placements.finish('m1', placeJob('p1', 'succeeded'));
    expect(placements.busy('m1')).toBe(false);
    expect(placements.of('m1')?.placed?.map((part) => part.role)).toEqual(['head', 'body']);
    // The next card of this character opens the editor once.
    expect(placements.of('m1')?.unseen).toBe(true);
    placements.seen('m1');
    expect(placements.of('m1')?.unseen).toBe(false);
  });

  it('read a result once, and refuse a new placement until it is read', async () => {
    start('m2', 'p2');
    const fetch = serve(both);
    const job = placeJob('p2', 'succeeded');
    const reading = placements.finish('m2', job);
    expect(placements.busy('m2')).toBe(true);
    expect(placements.send('m2', inputs)).toBe(false);
    await Promise.all([reading, placements.finish('m2', job)]);
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(placements.of('m2')?.placed).toHaveLength(2);
  });

  it('keep the last result while a new placement runs, and record a failure', async () => {
    start('m3', 'p3');
    serve(both);
    await placements.finish('m3', placeJob('p3', 'succeeded'));
    start('m3', 'p4');
    expect(placements.of('m3')?.placed).toHaveLength(2);
    await placements.finish('m3', placeJob('p4', 'failed'));
    expect(placements.of('m3')?.failure).toBeTruthy();
    expect(placements.of('m3')?.placed).toHaveLength(2);
    expect(placements.busy('m3')).toBe(false);
  });

  it('stop waiting for a deleted job, and ignore a job that is not the one waited for', async () => {
    start('m4', 'p5');
    await placements.finish('m4', placeJob('other', 'succeeded'));
    expect(placements.of('m4')?.pending).toBe('p5');
    placements.forgetJobs(['p5']);
    expect(placements.busy('m4')).toBe(false);
    expect(placements.send('m4', inputs)).toBe(true);
  });

  it('stay busy while the request that makes the job is on its way', () => {
    expect(placements.send('m5', inputs)).toBe(true);
    expect(placements.send('m5', inputs)).toBe(false);
    placements.sent('m5', undefined);
    expect(placements.busy('m5')).toBe(false);
  });
});
