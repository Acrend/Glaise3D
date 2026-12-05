// The animation model forbids commercial use, so it is downloaded only when the user agrees
// (ADR 0021, decision 8). Nothing is remembered: the files on disk are the answer, and a job
// that finds them missing fails with `model_missing`.
import type { Job } from '../api/types';
import { ANIMATION_TASK } from './params';

/** True for an animation that failed only because its model is not on the machine yet. */
export function asksForConsent(job: Job): boolean {
  return (
    job.task === ANIMATION_TASK && job.state === 'failed' && job.error?.code === 'model_missing'
  );
}

/** The parameters to send again once the user agreed: the same ones, plus `download`. */
export function paramsWithDownload(job: Job): Record<string, unknown> {
  return { ...(job.params as Record<string, unknown>), download: true };
}
