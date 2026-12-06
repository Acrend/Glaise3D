import { describe, expect, it } from 'vitest';
import type { Job } from '../api/types';
import { applyJob, hasEnded, missingJobs } from './reducer';

function job(id: string, created_at: number, overrides: Partial<Job> = {}): Job {
  return {
    id,
    task: 'image.generate',
    params: {},
    state: 'queued',
    worker: 'image',
    created_at,
    creation: id,
    ...overrides
  };
}

describe('applyJob', () => {
  it('adds an unknown job at its place, most recent first', () => {
    const list = [job('b', 200), job('a', 100)];
    const result = applyJob(list, job('c', 150));
    expect(result.map((j) => j.id)).toEqual(['b', 'c', 'a']);
  });

  it('replaces a known job in place', () => {
    const list = [job('b', 200), job('a', 100)];
    const running = job('a', 100, { state: 'running' });
    const result = applyJob(list, running);
    expect(result).toHaveLength(2);
    expect(result[1]).toBe(running);
  });

  it('does not modify the list it is given', () => {
    const list = [job('a', 100)];
    applyJob(list, job('b', 200));
    expect(list).toHaveLength(1);
  });

  it('keeps the order stable for jobs created in the same millisecond', () => {
    const result = applyJob([job('a', 100)], job('b', 100));
    expect(result.map((j) => j.id)).toEqual(['b', 'a']);
  });

  it('ignores a late event that would reopen an ended job', () => {
    const ended = job('a', 100, { state: 'cancelled' });
    const result = applyJob([ended], job('a', 100, { state: 'running' }));
    expect(result[0]).toBe(ended);
  });

  it('accepts an ended state over a running one', () => {
    const done = job('a', 100, { state: 'succeeded' });
    expect(applyJob([job('a', 100, { state: 'running' })], done)[0]).toBe(done);
  });
});

describe('hasEnded', () => {
  it('tells running work from finished work', () => {
    expect(hasEnded('queued')).toBe(false);
    expect(hasEnded('running')).toBe(false);
    expect(hasEnded('interrupted')).toBe(true);
  });
});

describe('missingJobs', () => {
  const none = new Set<string>();

  it('finds the jobs the server no longer lists', () => {
    const shown = [job('c', 300), job('b', 200), job('a', 100)];
    expect(missingJobs(shown, [job('c', 300), job('a', 100)], none)).toEqual({
      gone: ['b'],
      unsure: []
    });
  });

  it('finds every job when the server lists none', () => {
    expect(missingJobs([job('a', 100)], [], none)).toEqual({ gone: ['a'], unsure: [] });
  });

  it('is unsure of a job older than a full list: it may only be beyond the limit', () => {
    const shown = [job('d', 400), job('c', 300), job('b', 200), job('a', 100)];
    const fetched = [job('d', 400), job('b', 200)];
    expect(missingJobs(shown, fetched, none, 2)).toEqual({ gone: ['c'], unsure: ['a'] });
  });

  it('keeps a job delivered while the list was fetched', () => {
    const shown = [job('n', 500), job('a', 100)];
    expect(missingJobs(shown, [job('a', 100)], new Set(['n']))).toEqual({ gone: [], unsure: [] });
  });
});
