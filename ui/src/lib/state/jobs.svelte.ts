import { api } from '../api/client';
import type { Job, Step } from '../api/types';
import { applyJob, missingJobs } from '../jobs/reducer';
import { withStepChoices } from '../models/choices';
import { placements } from './placements.svelte';
import { system } from './system.svelte';

let list = $state<Job[]>([]);
let selectedId = $state<string | null>(null);
let failure = $state<string | null>(null);
const deleted = new Set<string>();

// While the list of jobs is fetched again, the jobs that the event stream or a request of this
// window delivered are noted: they exist even when the list was made before them. One set per
// refresh in flight.
const watching = new Set<Set<string>>();

function accept(current: Job[], incoming: Job) {
  return deleted.has(incoming.id) ? current : applyJob(current, incoming);
}

/** Accepts a job the server has just sent: from the event stream or as the answer to a request. */
function arrived(current: Job[], incoming: Job) {
  for (const fresh of watching) fresh.add(incoming.id);
  return accept(current, incoming);
}

// How many jobs are asked about at once, after a reconnection, when the list cannot tell.
const LOOKUPS_AT_ONCE = 4;

/** The jobs among `ids` that the server no longer knows. */
async function vanished(ids: readonly string[], failureMessage: string): Promise<string[]> {
  const found: string[] = [];
  for (let start = 0; start < ids.length; start += LOOKUPS_AT_ONCE) {
    const batch = ids.slice(start, start + LOOKUPS_AT_ONCE);
    const answers = await Promise.all(batch.map((id) => api.job(id, failureMessage)));
    batch.forEach((id, index) => {
      if (answers[index] === null) found.push(id);
    });
  }
  return found;
}

/** Records why an action failed, to show it next to the controls. */
function fail(error: unknown, fallback: string) {
  failure = error instanceof Error ? error.message : fallback;
}

/** Waits for a request that makes a job, adds the job to the list and selects it. */
async function adopt(request: Promise<Job>, failureMessage: string) {
  failure = null;
  try {
    const job = await request;
    list = arrived(list, job);
    selectedId = job.id;
    return job;
  } catch (error) {
    fail(error, failureMessage);
    return undefined;
  }
}

export const jobs = {
  get list() {
    return list;
  },
  get selected(): Job | undefined {
    return list.find((job) => job.id === selectedId);
  },
  get selectedId() {
    return selectedId;
  },
  /** Why the last user action failed, to show next to the controls. */
  get failure() {
    return failure;
  },
  clearFailure() {
    failure = null;
  },

  fail,

  select(id: string) {
    selectedId = id;
  },

  /** Makes the jobs of a creation known here, wherever they are in time, and selects one. */
  show(known: readonly Job[], select: string | undefined) {
    list = known.reduce(accept, list);
    if (select && !deleted.has(select)) selectedId = select;
  },

  /** Forgets jobs that were deleted, here or from another window. */
  forget(ids: readonly string[]) {
    for (const id of ids) deleted.add(id);
    placements.forgetJobs(ids);
    const selected = list.find((job) => job.id === selectedId);
    list = list.filter((job) => !ids.includes(job.id));
    if (!selected || !ids.includes(selected.id)) return;
    // What was shown is gone: fall back on what it was made from, when that is still there.
    selectedId = list.find((job) => job.id === selected.parent)?.id ?? null;
  },

  /** Applies a job that arrived from the event stream. */
  apply(job: Job) {
    list = arrived(list, job);
  },

  /** Loads the server's list: at start and after every reconnection. */
  async refresh(failureMessage: string) {
    const fresh = new Set<string>();
    watching.add(fresh);
    try {
      // Merge rather than assign, so an event that arrived during the request is not lost.
      const fetched = await api.jobs(failureMessage);
      list = fetched.reduce(accept, list);
      // A job deleted while the stream was down sent its `deleted` event to nobody: forget it now,
      // the same way, so a selection on it falls back on its parent. A job shown from the library
      // may be older than the list covers: the server is asked about it.
      const { gone, unsure } = missingJobs(list, fetched, fresh);
      if (gone.length) this.forget(gone);
      const lost = await vanished(unsure, failureMessage);
      if (lost.length) this.forget(lost);
    } finally {
      watching.delete(fresh);
    }
  },

  /** Creates a job and selects it. Returns whether it worked; the reason is in `failure`. */
  async create(
    task: string,
    params: Record<string, unknown>,
    failureMessage: string,
    then?: Step[]
  ) {
    const steps = then && withStepChoices(then, system.choiceParams);
    return !!(await adopt(
      api.createJob(task, { ...system.choiceParams(task), ...params }, failureMessage, steps),
      failureMessage
    ));
  },

  /**
   * Creates a job that joins the creation of `attachTo` (a garment drawn for a rig), without
   * selecting it: the user stays on what they were looking at. Returns the job, if it was made.
   */
  async attach(
    task: string,
    params: Record<string, unknown>,
    attachTo: string,
    failureMessage: string,
    then?: Step[]
  ): Promise<Job | undefined> {
    failure = null;
    const steps = then && withStepChoices(then, system.choiceParams);
    try {
      const job = await api.createJob(
        task,
        { ...system.choiceParams(task), ...params },
        failureMessage,
        steps,
        attachTo
      );
      list = arrived(list, job);
      return job;
    } catch (error) {
      fail(error, failureMessage);
      return undefined;
    }
  },

  /**
   * Creates several jobs of one task, in order, and selects the first unless told not to.
   * Stops at the first refusal: the jobs already created stay. Returns the jobs created.
   */
  async createMany(
    task: string,
    each: Record<string, unknown>[],
    failureMessage: string,
    select = true,
    then?: Step[]
  ): Promise<Job[]> {
    failure = null;
    const created: Job[] = [];
    const selected = system.choiceParams(task);
    const steps = then && withStepChoices(then, system.choiceParams);
    for (const params of each) {
      try {
        const job = await api.createJob(task, { ...selected, ...params }, failureMessage, steps);
        list = arrived(list, job);
        created.push(job);
      } catch (error) {
        fail(error, failureMessage);
        break;
      }
    }
    if (select && created[0]) selectedId = created[0].id;
    return created;
  },

  /** Sends a picture file; the job it becomes is selected like a created one. */
  importImage(file: File, failureMessage: string, refusedMessage: string) {
    return adopt(api.importImage(file, failureMessage, refusedMessage), failureMessage);
  },

  /** Deletes a job and everything made from it. `atWorkMessage` says why the server refused. */
  async remove(id: string, failureMessage: string, atWorkMessage: string) {
    failure = null;
    try {
      this.forget(await api.deleteJob(id, failureMessage, atWorkMessage));
    } catch (error) {
      fail(error, failureMessage);
    }
  },

  async cancel(id: string, failureMessage: string) {
    failure = null;
    try {
      // The answer first, the list after. The answer shows the job as the server read it, and
      // the job may end while the answer travels: a list read before the request would put that
      // older job back over what the event stream said since, and the job would stay "running".
      // Read after it, the list holds the end the stream told, and `applyJob` never takes an
      // ended job back to an earlier state: both are needed, the order here and that guard.
      const answered = await api.cancelJob(id, failureMessage);
      list = arrived(list, answered);
      return true;
    } catch (error) {
      fail(error, failureMessage);
      return false;
    }
  }
};
