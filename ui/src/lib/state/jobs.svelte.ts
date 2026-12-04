import { api } from '../api/client';
import type { Job } from '../api/types';
import { applyJob } from '../jobs/reducer';

let list = $state<Job[]>([]);
let selectedId = $state<string | null>(null);
let failure = $state<string | null>(null);

/** Records why an action failed, to show it next to the controls. */
function fail(error: unknown, fallback: string) {
  failure = error instanceof Error ? error.message : fallback;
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

  /** Applies a job that arrived from the event stream. */
  apply(job: Job) {
    list = applyJob(list, job);
  },

  /** Loads the server's list: at start and after every reconnection. */
  async refresh(failureMessage: string) {
    // Merge rather than assign, so an event that arrived during the request is not lost.
    const fetched = await api.jobs(failureMessage);
    list = fetched.reduce(applyJob, list);
  },

  /** Creates a job and selects it. Returns whether it worked; the reason is in `failure`. */
  async create(task: string, params: Record<string, unknown>, failureMessage: string) {
    failure = null;
    try {
      const job = await api.createJob(task, params, failureMessage);
      list = applyJob(list, job);
      selectedId = job.id;
      return true;
    } catch (error) {
      fail(error, failureMessage);
      return false;
    }
  },

  async cancel(id: string, failureMessage: string) {
    failure = null;
    try {
      list = applyJob(list, await api.cancelJob(id, failureMessage));
    } catch (error) {
      fail(error, failureMessage);
    }
  }
};
