import { api } from '../api/client';
import type { Creation, Job } from '../api/types';
import {
  applyCreation,
  applyJobToCreations,
  matchesSearch,
  removeJobsFromCreations
} from '../library/creations';
import { jobs } from './jobs.svelte';

let creations = $state<Creation[]>([]);
let search = $state('');
let loaded = $state(false);

/** Counts the list requests, so that a slow answer to an old search cannot replace a newer one. */
let latestRequest = 0;
/** Creations being fetched, so that a burst of events about one of them asks only once. */
const fetching = new Set<string>();

export const library = {
  /** Most recently updated first; filtered by `search` when there is one. */
  get creations() {
    return creations;
  },
  get search() {
    return search;
  },
  /** False until the first answer of the server: "nothing yet" must not flash before it. */
  get loaded() {
    return loaded;
  },

  /** Loads the list for the current search: at start, after a reconnection, on a new search. */
  async refresh(failureMessage: string) {
    const request = ++latestRequest;
    try {
      const fetched = await api.creations(search, failureMessage);
      if (request !== latestRequest) return;
      creations = fetched;
      loaded = true;
    } catch (error) {
      // Shown where every failed request is shown, at the top of the page.
      if (request === latestRequest) jobs.fail(error, failureMessage);
    }
  },

  async setSearch(text: string, failureMessage: string) {
    search = text;
    await this.refresh(failureMessage);
  },

  /** Applies a job that arrived from the event stream. */
  apply(job: Job, failureMessage: string) {
    const known = creations.some((creation) => creation.id === job.creation);
    const starts = job.id === job.creation;
    // With a search shown, only what it would find may enter the list.
    if (!known && search.trim() !== '' && !(starts && matchesSearch(job, search))) return;

    const next = applyJobToCreations(creations, job);
    if (next) {
      creations = next;
      return;
    }
    // A job of a creation that is not listed (older than the list reaches): fetch it whole.
    if (fetching.has(job.creation)) return;
    fetching.add(job.creation);
    api
      .creation(job.creation, failureMessage)
      .then((creation) => (creations = applyCreation(creations, creation)))
      .catch((error: unknown) => jobs.fail(error, failureMessage))
      .finally(() => fetching.delete(job.creation));
  },

  /** Forgets jobs that were deleted. */
  forget(ids: readonly string[]) {
    creations = removeJobsFromCreations(creations, ids);
  }
};
