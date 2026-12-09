import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Job } from '../api/types';

// The server, as each test sets it: the answer to `GET /api/v1/jobs` (or a promise the test
// resolves later), the jobs `GET /api/v1/jobs/{id}` still finds, and the answer to
// `POST /api/v1/jobs/{id}/cancel`.
const server: {
  jobs: Job[] | Promise<Job[]>;
  existing: Set<string>;
  asked: string[];
  cancelled: Promise<Job>;
} = {
  jobs: [],
  existing: new Set(),
  asked: [],
  // Never answered, until a test sets it.
  cancelled: new Promise(() => {})
};
vi.mock('../api/client', () => ({
  api: {
    jobs: async () => server.jobs,
    job: async (id: string) => {
      server.asked.push(id);
      return server.existing.has(id) ? ({ id } as Job) : null;
    },
    cancelJob: () => server.cancelled
  }
}));
vi.mock('./system.svelte', () => ({ system: { choiceParams: () => ({}) } }));
const { jobs } = await import('./jobs.svelte');
const { JOB_LIST_LIMIT } = await import('../jobs/reducer');

const job = (id: string, created_at: number, parent?: string): Job => ({
  id,
  creation: 'c',
  created_at,
  state: 'succeeded',
  task: 'image.generate',
  params: {},
  worker: 'image',
  ...(parent && { parent })
});

// Start each test from an empty list: forget what the previous one left. The store never
// takes a forgotten job back, so each test uses identifiers of its own.
const forgetEverything = () => jobs.forget(jobs.list.map((known) => known.id));

// A full answer: the most recent jobs, newer than anything else the tests use.
const full = () =>
  Array.from({ length: JOB_LIST_LIMIT }, (_, index) => job(`recent-${index}`, 10_000 - index));

describe('jobs.refresh after a reconnection', () => {
  beforeEach(async () => {
    server.jobs = [];
    server.existing = new Set();
    server.asked = [];
    forgetEverything();
  });

  it('forgets the jobs another window deleted while the stream was down', async () => {
    server.jobs = [job('b', 2, 'a'), job('a', 1)];
    await jobs.refresh('failed');
    jobs.select('b');
    // `b` is deleted elsewhere and its `deleted` event is missed.
    server.jobs = [job('a', 1)];
    await jobs.refresh('failed');
    expect(jobs.list.map((known) => known.id)).toEqual(['a']);
    expect(jobs.selected?.id).toBe('a');
  });

  it('keeps a job the stream delivered while the list was being fetched', async () => {
    let answer: (list: Job[]) => void = () => {};
    server.jobs = new Promise((resolve) => (answer = resolve));
    const refreshed = jobs.refresh('failed');
    jobs.apply(job('new', 3));
    answer([job('old', 1)]);
    await refreshed;
    expect(jobs.list.map((known) => known.id)).toEqual(['new', 'old']);
  });

  it('asks about the older jobs a full list cannot vouch for, and forgets only the deleted', async () => {
    // Two old creations opened from the library: one still exists, one was deleted elsewhere.
    jobs.show([job('kept', 5), job('lost', 4)], undefined);
    server.existing = new Set(['kept']);
    server.jobs = full();
    await jobs.refresh('failed');
    expect(server.asked.sort()).toEqual(['kept', 'lost']);
    const ids = jobs.list.map((known) => known.id);
    expect(ids).toContain('kept');
    expect(ids).not.toContain('lost');
  });
});

describe('jobs.cancel', () => {
  beforeEach(() => {
    // Never answered, until the test sets it: no test inherits the answer of another.
    server.cancelled = new Promise(() => {});
    forgetEverything();
  });

  it('keeps the end of a job that the stream told while the cancellation was answered', async () => {
    const running: Job = { ...job('late', 1), state: 'running' };
    jobs.apply(running);
    // The server answers with the job as it read it: still running.
    let answer: (answered: Job) => void = () => {};
    server.cancelled = new Promise((resolve) => (answer = resolve));
    const cancelled = jobs.cancel('late', 'failed');
    // The job ends meanwhile, and the stream says so before the answer is read.
    jobs.apply(job('late', 1));
    answer(running);
    expect(await cancelled).toBe(true);
    expect(jobs.list.map((known) => known.state)).toEqual(['succeeded']);
  });

  it('says why a cancellation was refused and leaves the list as it is', async () => {
    jobs.apply({ ...job('ended', 1), state: 'running' });
    server.cancelled = Promise.reject(new Error('the job has already ended'));
    expect(await jobs.cancel('ended', 'failed')).toBe(false);
    expect(jobs.failure).toBe('the job has already ended');
    expect(jobs.list.map((known) => known.state)).toEqual(['running']);
  });
});
