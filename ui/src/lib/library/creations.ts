// The library, as plain functions: a creation is a first job (a picture, generated or brought)
// with every job made from it. The server sends creations whole; these functions keep them
// current as jobs arrive from the event stream, and answer what the screens ask about them.
import type { Artefact, Creation, Job } from '../api/types';
import { imageOf, modelOf } from '../jobs/inspect';
import { applyJob, hasEnded } from '../jobs/reducer';

/** Most recently updated first, as the API lists them; the identifier breaks ties. */
function latestFirst(a: Creation, b: Creation): number {
  return b.updated_at - a.updated_at || b.id.localeCompare(a.id);
}

/**
 * Whether a creation belongs in the library: its first job gave a picture or may still give
 * one. A first job that failed or was cancelled left nothing to build on; the server does not
 * list it either.
 */
function isAlive(creation: Creation): boolean {
  const origin = originOf(creation);
  return !!origin && (origin.state === 'succeeded' || !hasEnded(origin.state));
}

/** A creation with its jobs oldest first and the date of the latest one. */
function withJobs(id: string, jobs: readonly Job[]): Creation {
  // `applyJob` keeps jobs newest first; a creation reads the other way, from its first job.
  const oldestFirst = [...jobs].sort(
    (a, b) => a.created_at - b.created_at || a.id.localeCompare(b.id)
  );
  return {
    id,
    jobs: oldestFirst,
    updated_at: Math.max(...oldestFirst.map((job) => job.created_at))
  };
}

/**
 * Applies a job received from the event stream to the creations. The input is untouched.
 *
 * Returns null when the job belongs to a creation that is not in the list and is not its first
 * job: the rest of that creation is unknown here, so the caller has to fetch it.
 */
export function applyJobToCreations(
  creations: readonly Creation[],
  incoming: Job
): Creation[] | null {
  const known = creations.find((creation) => creation.id === incoming.creation);
  if (!known && incoming.id !== incoming.creation) return null;
  const updated = withJobs(incoming.creation, applyJob(known?.jobs ?? [], incoming));
  const others = creations.filter((creation) => creation.id !== updated.id);
  return isAlive(updated) ? [...others, updated].sort(latestFirst) : others;
}

/** Puts a creation fetched from the server in the list, in place of what was known of it. */
export function applyCreation(creations: readonly Creation[], incoming: Creation): Creation[] {
  return [...creations.filter((creation) => creation.id !== incoming.id), incoming].sort(
    latestFirst
  );
}

/** Forgets deleted jobs. A creation that lost its first job is gone with it. */
export function removeJobsFromCreations(
  creations: readonly Creation[],
  deleted: readonly string[]
): Creation[] {
  const gone = new Set(deleted);
  return creations
    .filter((creation) => !gone.has(creation.id))
    .map((creation) => {
      const jobs = creation.jobs.filter((job) => !gone.has(job.id));
      return jobs.length === creation.jobs.length ? creation : withJobs(creation.id, jobs);
    });
}

/**
 * Whether a first job would be found by the library search: one of its text parameters (its
 * prompt, its file name) contains the text, whatever the case. The server applies the same rule
 * to the creations it lists; this one decides for a creation that starts while a search is shown.
 */
export function matchesSearch(origin: Job, search: string): boolean {
  const wanted = search.trim().toLowerCase();
  if (wanted === '') return true;
  return Object.values(origin.params as Record<string, unknown>).some(
    (value) => typeof value === 'string' && value.toLowerCase().includes(wanted)
  );
}

/** The first job of a creation: the picture everything else was made from. */
export function originOf(creation: Creation): Job | undefined {
  return creation.jobs.find((job) => job.id === creation.id);
}

/** The picture that stands for a creation, once its first job has one. */
export function coverOf(creation: Creation): Artefact | undefined {
  const origin = originOf(creation);
  return origin && imageOf(origin);
}

export interface CreationSummary {
  /** Finished 3D models, exports included. */
  models: number;
  /** Jobs still queued or running. */
  working: number;
}

export function summaryOf(creation: Creation): CreationSummary {
  return {
    models: creation.jobs.filter((job) => job.state === 'succeeded' && modelOf(job)).length,
    working: creation.jobs.filter((job) => !hasEnded(job.state)).length
  };
}

/**
 * The job to show when a creation is opened: what is at work if anything is, otherwise its
 * latest 3D model, otherwise its latest result, otherwise its latest job.
 */
export function jobToOpen(creation: Creation): Job | undefined {
  const newestFirst = [...creation.jobs].reverse();
  return (
    newestFirst.find((job) => !hasEnded(job.state)) ??
    newestFirst.find((job) => job.state === 'succeeded' && modelOf(job)) ??
    newestFirst.find((job) => job.state === 'succeeded') ??
    newestFirst[0]
  );
}

export interface LineEntry {
  job: Job;
  /** How many jobs stand between this one and the first of the line: 0 for the picture. */
  depth: number;
}

/**
 * The jobs of one creation as a tree read top to bottom: each job is followed by the jobs made
 * from it, oldest first. A job whose parent is not in the list is shown at the top level.
 */
export function lineOf(jobs: readonly Job[], creation: string): LineEntry[] {
  const members = jobs
    .filter((job) => job.creation === creation)
    .sort((a, b) => a.created_at - b.created_at || a.id.localeCompare(b.id));
  const ids = new Set(members.map((job) => job.id));
  const entries: LineEntry[] = [];
  const add = (job: Job, depth: number) => {
    entries.push({ job, depth });
    for (const child of members) if (child.parent === job.id) add(child, depth + 1);
  };
  for (const job of members) if (!job.parent || !ids.has(job.parent)) add(job, 0);
  return entries;
}

/** How many of the known jobs were made from this one, directly or not. */
export function descendantCount(jobs: readonly Job[], id: string): number {
  const children = jobs.filter((job) => job.parent === id);
  return children.reduce((count, child) => count + 1 + descendantCount(jobs, child.id), 0);
}
