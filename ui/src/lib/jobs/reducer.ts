import type { Job, JobState } from '../api/types';

const ENDED: readonly JobState[] = ['succeeded', 'failed', 'cancelled', 'interrupted'];

/** True once a job can no longer change. */
export function hasEnded(state: JobState): boolean {
  return ENDED.includes(state);
}

/** Most recent first, as the API lists them; the identifier breaks ties so the order is stable. */
function newestFirst(a: Job, b: Job): number {
  return b.created_at - a.created_at || b.id.localeCompare(a.id);
}

/**
 * Applies a job received from the event stream (or from a request) to the list: it replaces the
 * job with the same identifier or is added. The list is returned sorted and the input is untouched.
 *
 * An ended job is never taken back to an earlier state. A late event can overtake a more recent
 * answer, for example when a job is cancelled while its last progress event is still in flight.
 */
export function applyJob(jobs: readonly Job[], incoming: Job): Job[] {
  const known = jobs.find((job) => job.id === incoming.id);
  if (known && hasEnded(known.state) && !hasEnded(incoming.state)) return [...jobs];
  return [...jobs.filter((job) => job.id !== incoming.id), incoming].sort(newestFirst);
}
