import { api } from '../api/client';
import type { Job, Step } from '../api/types';
import { applyJob } from '../jobs/reducer';
import { withStepChoices } from '../models/choices';
import { system } from './system.svelte';

let list = $state<Job[]>([]);
let selectedId = $state<string | null>(null);
let failure = $state<string | null>(null);
const deleted = new Set<string>();

function accept(current: Job[], incoming: Job) {
  return deleted.has(incoming.id) ? current : applyJob(current, incoming);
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
    list = accept(list, job);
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
    const selected = list.find((job) => job.id === selectedId);
    list = list.filter((job) => !ids.includes(job.id));
    if (!selected || !ids.includes(selected.id)) return;
    // What was shown is gone: fall back on what it was made from, when that is still there.
    selectedId = list.find((job) => job.id === selected.parent)?.id ?? null;
  },

  /** Applies a job that arrived from the event stream. */
  apply(job: Job) {
    list = accept(list, job);
  },

  /** Loads the server's list: at start and after every reconnection. */
  async refresh(failureMessage: string) {
    // Merge rather than assign, so an event that arrived during the request is not lost.
    const fetched = await api.jobs(failureMessage);
    list = fetched.reduce(accept, list);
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
        list = accept(list, job);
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
  importImage(file: File, failureMessage: string) {
    return adopt(api.importImage(file, failureMessage), failureMessage);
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
      list = accept(list, await api.cancelJob(id, failureMessage));
      return true;
    } catch (error) {
      fail(error, failureMessage);
      return false;
    }
  }
};
