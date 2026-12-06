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

/** How many jobs `GET /api/v1/jobs` returns when no `limit` is given: the most recent ones. */
export const JOB_LIST_LIMIT = 100;

/**
 * What a fresh list from the server says about the jobs shown here. Missed `deleted` events are
 * not replayed, so a job deleted from another window while the event stream was down is only
 * found missing.
 *
 * - `gone`: missing from the list though the list covers it: deleted.
 * - `unsure`: missing, but older than every job of a full list (the server lists only the `limit`
 *   most recent ones): it may still exist, as an old creation opened from the library does. Ask
 *   the server about each.
 *
 * `fresh` names the jobs that the event stream or a request of this window delivered while the
 * list was being fetched: they exist, even if the list was made before them.
 */
export function missingJobs(
  shown: readonly Job[],
  fetched: readonly Job[],
  fresh: ReadonlySet<string>,
  limit = JOB_LIST_LIMIT
): { gone: string[]; unsure: string[] } {
  const listed = new Set(fetched.map((job) => job.id));
  const everything = fetched.length < limit;
  const oldest = Math.min(...fetched.map((job) => job.created_at));
  const missing = shown.filter((job) => !listed.has(job.id) && !fresh.has(job.id));
  const covered = (job: Job) => everything || job.created_at > oldest;
  return {
    gone: missing.filter(covered).map((job) => job.id),
    unsure: missing.filter((job) => !covered(job)).map((job) => job.id)
  };
}
