// The library, as plain functions: a creation is a first job (a picture, generated or brought)
// with every job made from it. The server sends creations whole; these functions keep them
// current as jobs arrive from the event stream, and answer what the screens ask about them.
import type {
  Artefact,
  Creation,
  CreationOrder,
  Job,
  ModelFilter,
  PictureOrigin
} from '../api/types';
import { artefactsOf, imageOf, jobPrompt, modelOf } from '../jobs/inspect';
import { ASSEMBLY_PLACE_TASK, IMAGE_CHARACTER_TASK, IMPORT_TASK } from '../jobs/params';
import { applyJob, hasEnded } from '../jobs/reducer';
import { latestReview, reviewedPath } from '../jobs/review';

/**
 * What the library is asked to show: a search, two filters that add up, and an order. It is
 * sent to the server, which answers the list; the same rules are written here to keep that list
 * true while jobs arrive from the event stream.
 */
export interface LibraryView {
  search: string;
  picture: PictureOrigin | 'all';
  models: ModelFilter | 'all';
  order: CreationOrder;
}

export const DEFAULT_VIEW: LibraryView = {
  search: '',
  picture: 'all',
  models: 'all',
  order: 'updated'
};

/** True when the view leaves creations out: then a creation the list lacks may just not match. */
export function isNarrowed(view: LibraryView): boolean {
  return view.search.trim() !== '' || view.picture !== 'all' || view.models !== 'all';
}

/** When a creation started: the date of its first job (jobs are kept oldest first). */
function startedAt(creation: Creation): number {
  return creation.jobs[0]?.created_at ?? creation.updated_at;
}

const latestFirst = (a: Creation, b: Creation) =>
  b.updated_at - a.updated_at || b.id.localeCompare(a.id);

/** Best mark first; a creation that was never reviewed comes after every one that was. */
function bestMarkFirst(a: Creation, b: Creation): number {
  const [markA, markB] = [summaryOf(a).score, summaryOf(b).score];
  if (markA === null || markB === null) {
    return Number(markA === null) - Number(markB === null) || latestFirst(a, b);
  }
  return markB - markA || latestFirst(a, b);
}

/** The orders of the API. The identifier breaks ties: it grows with time. */
const ORDERS: Record<CreationOrder, (a: Creation, b: Creation) => number> = {
  updated: latestFirst,
  mark: bestMarkFirst,
  newest: (a, b) => startedAt(b) - startedAt(a) || b.id.localeCompare(a.id),
  oldest: (a, b) => startedAt(a) - startedAt(b) || a.id.localeCompare(b.id)
};

/**
 * Whether a creation belongs in the library as `view` asks for it. In any view, its first job
 * must have given a picture or may still give one: a first job that failed or was cancelled
 * left nothing to build on, and the server does not list it either.
 */
export function belongs(creation: Creation, view: LibraryView): boolean {
  const origin = originOf(creation);
  if (!origin || (hasEnded(origin.state) && origin.state !== 'succeeded')) return false;
  if (!matchesSearch(origin, view.search)) return false;
  const brought = origin.task === IMPORT_TASK;
  if (view.picture !== 'all' && brought !== (view.picture === 'brought')) return false;
  const hasModel = summaryOf(creation).models > 0;
  return view.models === 'all' || hasModel === (view.models === 'with');
}

/** The creations a view shows, in its order. */
export function arrange(creations: readonly Creation[], view: LibraryView): Creation[] {
  return creations.filter((creation) => belongs(creation, view)).sort(ORDERS[view.order]);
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
 * Applies a job received from the event stream to the creations of a view. The input is
 * untouched. A creation that no longer belongs in the view leaves the list.
 *
 * Returns null when the job belongs to a creation that is not in the list and is not its first
 * job: the rest of that creation is unknown here, so the caller has to fetch it.
 */
export function applyJobToCreations(
  creations: readonly Creation[],
  incoming: Job,
  view: LibraryView = DEFAULT_VIEW
): Creation[] | null {
  const known = creations.find((creation) => creation.id === incoming.creation);
  if (!known && incoming.id !== incoming.creation) return null;
  const updated = withJobs(incoming.creation, applyJob(known?.jobs ?? [], incoming));
  const others = creations.filter((creation) => creation.id !== updated.id);
  return arrange([...others, updated], view);
}

/** Puts a creation fetched from the server in the list, in place of what was known of it. */
export function applyCreation(
  creations: readonly Creation[],
  incoming: Creation,
  view: LibraryView = DEFAULT_VIEW
): Creation[] {
  return arrange([...creations.filter((creation) => creation.id !== incoming.id), incoming], view);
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
  /** The mark out of 100 of the latest review of its picture, when it was reviewed. */
  score: number | null;
}

function scoreOf(creation: Creation): number | null {
  const cover = coverOf(creation);
  return (cover && latestReview(creation.jobs, cover.path)?.review.score) ?? null;
}

export function summaryOf(creation: Creation): CreationSummary {
  return {
    // By role, as the server counts them: a rig or a clip is a GLB too, but not one more model.
    models: creation.jobs.filter(
      (job) => job.state === 'succeeded' && artefactsOf(job).some(({ role }) => role === 'model')
    ).length,
    working: creation.jobs.filter((job) => !hasEnded(job.state)).length,
    score: scoreOf(creation)
  };
}

/** How many reviews one click may ask for: a click must not fill the queue for minutes. */
export const REVIEW_BATCH = 12;

/** A picture to review: its path, and what it was asked to show when a prompt made it. */
export interface PictureToReview {
  image: string;
  request: string | null;
}

/**
 * The pictures of `creations` that have no mark and no review on its way, in the order they are
 * shown, `limit` at most.
 */
export function unreviewed(
  creations: readonly Creation[],
  limit = REVIEW_BATCH
): PictureToReview[] {
  const pictures: PictureToReview[] = [];
  for (const creation of creations) {
    if (pictures.length >= limit) break;
    const cover = coverOf(creation);
    const origin = originOf(creation);
    if (!cover || !origin || summaryOf(creation).score !== null) continue;
    const onItsWay = creation.jobs.some(
      (job) => reviewedPath(job) === cover.path && !hasEnded(job.state)
    );
    if (!onItsWay) pictures.push({ image: cover.path, request: jobPrompt(origin) });
  }
  return pictures;
}

/**
 * The job to show when a creation is opened: what is at work if anything is, otherwise its
 * latest 3D model, otherwise its latest result that is a file (a review is read from its
 * picture), otherwise its latest result, otherwise its latest job.
 */
export function jobToOpen(creation: Creation): Job | undefined {
  const newestFirst = [...creation.jobs]
    .reverse()
    .filter((job) => job.task !== ASSEMBLY_PLACE_TASK);
  const front = newestFirst.find(
    (job) => job.task === IMAGE_CHARACTER_TASK && job.state === 'succeeded'
  );
  return (
    newestFirst.find((job) => !hasEnded(job.state)) ??
    newestFirst.find((job) => job.state === 'succeeded' && modelOf(job)) ??
    front ??
    newestFirst.find((job) => job.state === 'succeeded' && artefactsOf(job).length > 0) ??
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
