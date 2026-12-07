// The animation model forbids commercial use, so it is downloaded only when the user agrees
// (ADR 0021, decision 8). Nothing is remembered: the files on disk are the answer, and a job
// that finds them missing fails with `model_missing`.
import type { Job } from '../api/types';
import { ANIMATION_TASK, animationDraftOf } from './params';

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

/** Finds the missing-model failures on this rig that still need a retry. */
export function refusedClipsOf(selected: Job, jobs: readonly Job[]): Job[] {
  const rig = (selected.params as { rig?: unknown } | null)?.rig;
  if (!asksForConsent(selected) || typeof rig !== 'string') return [];

  const attempts = jobs
    .filter(
      (job) => job.task === ANIMATION_TASK && (job.params as { rig?: unknown } | null)?.rig === rig
    )
    .sort((a, b) => a.created_at - b.created_at || a.id.localeCompare(b.id));
  const pending = new Map<string, Job[]>();

  for (const job of attempts) {
    const draft = animationDraftOf(job.params);
    const key = JSON.stringify([draft.prompt, draft.tries, draft.loop]);
    const failed = pending.get(key) ?? [];
    if (asksForConsent(job)) {
      failed.push(job);
      pending.set(key, failed);
    } else if (
      (job.params as { download?: boolean }).download === true &&
      (job.state === 'queued' || job.state === 'running' || job.state === 'succeeded')
    ) {
      // One accepted retry covers one refusal, even if the same caption was requested twice.
      failed.shift();
    }
  }

  const remaining = new Set([...pending.values()].flat());
  return attempts.filter((job) => remaining.has(job));
}

/**
 * The missing-model refusals that an accepted retry with the download has answered. Once the
 * clips run again, the old refusals are left out of the lists: they would read as failures above
 * the clips that worked.
 */
export function answeredRefusals(jobs: readonly Job[]): Set<string> {
  const answered = new Set<string>();
  const rigs = new Set<unknown>();
  for (const refusal of jobs.filter(asksForConsent)) {
    const rig = (refusal.params as { rig?: unknown } | null)?.rig;
    if (rigs.has(rig)) continue;
    rigs.add(rig);
    const open = new Set(refusedClipsOf(refusal, jobs).map((job) => job.id));
    for (const job of jobs) {
      const sameRig = (job.params as { rig?: unknown } | null)?.rig === rig;
      if (sameRig && asksForConsent(job) && !open.has(job.id)) answered.add(job.id);
    }
  }
  return answered;
}
