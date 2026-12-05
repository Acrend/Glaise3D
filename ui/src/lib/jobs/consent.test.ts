import { describe, expect, it } from 'vitest';
import type { Job } from '../api/types';
import { asksForConsent, paramsWithDownload } from './consent';
import { animationParams } from './params';

function animation(overrides: Partial<Job>): Job {
  return {
    id: 'a',
    task: 'animation.generate',
    params: animationParams('jobs/r/rig.glb', 'waves', 2, true),
    state: 'failed',
    worker: 'animation',
    created_at: 1,
    creation: 'p',
    error: { code: 'model_missing', message: 'The model is not on this machine.' },
    ...overrides
  };
}

describe('asksForConsent', () => {
  it('is true for an animation that failed because its model is missing', () => {
    expect(asksForConsent(animation({}))).toBe(true);
  });

  it('is false for any other error', () => {
    expect(asksForConsent(animation({ error: { code: 'internal', message: 'x' } }))).toBe(false);
    expect(asksForConsent(animation({ error: undefined }))).toBe(false);
  });

  it('is false unless the job failed', () => {
    expect(asksForConsent(animation({ state: 'cancelled' }))).toBe(false);
    expect(asksForConsent(animation({ state: 'running' }))).toBe(false);
  });

  it('is false for another task: its plain failure is shown', () => {
    expect(asksForConsent(animation({ task: 'rig.generate' }))).toBe(false);
  });
});

describe('paramsWithDownload', () => {
  it('sends the same parameters again, plus `download`', () => {
    const failed = animation({});
    expect(paramsWithDownload(failed)).toEqual({
      rig: 'jobs/r/rig.glb',
      prompt: 'waves',
      tries: 2,
      loop: true,
      download: true
    });
  });

  it('leaves the failed job untouched', () => {
    const failed = animation({});
    paramsWithDownload(failed);
    expect('download' in (failed.params as object)).toBe(false);
  });
});
