import { api } from '../api/client';
import type { Creation, Job } from '../api/types';
import { hasEnded } from '../jobs/reducer';
import {
  DEFAULT_VIEW,
  applyCreation,
  applyJobToCreations,
  isNarrowed,
  removeJobsFromCreations,
  type LibraryView
} from '../library/creations';
import { jobs } from './jobs.svelte';

/** How long events may keep coming before the list is asked again, when it has to be. */
const REFRESH_DELAY_MS = 300;

let creations = $state<Creation[]>([]);
let view = $state<LibraryView>(DEFAULT_VIEW);
let loaded = $state(false);
/** How many creations the view holds on the server; the list holds the first pages of them. */
let total = $state(0);
let loadingMore = $state(false);

/** Counts the list requests, so that a slow answer to an old view cannot replace a newer one. */
let latestRequest = 0;
/** Creations being fetched, so that a burst of events about one of them asks only once. */
const fetching = new Set<string>();
let pendingRefresh: ReturnType<typeof setTimeout> | undefined;

export const library = {
  /** The creations the view asks for, in its order. */
  get creations() {
    return creations;
  },
  /** The search, the filters and the order in force. */
  get view() {
    return view;
  },
  /** False until the first answer of the server: "nothing yet" must not flash before it. */
  get loaded() {
    return loaded;
  },

  /** How many creations the view holds in all, listed or not yet. */
  get total() {
    return Math.max(total, creations.length);
  },
  /** True while the next page is on its way. */
  get loadingMore() {
    return loadingMore;
  },

  /** Adds the next page of the view to the list. */
  async more(failureMessage: string) {
    if (loadingMore || creations.length >= total) return;
    const request = latestRequest;
    loadingMore = true;
    try {
      const page = await api.creations(view, failureMessage, creations.length);
      // The view changed meanwhile: its own answer is the one to show.
      if (request !== latestRequest) return;
      const listed = new Set(creations.map((creation) => creation.id));
      creations = [...creations, ...page.creations.filter((creation) => !listed.has(creation.id))];
      // An empty page means the list reached the end, whatever was counted before.
      total = page.creations.length === 0 ? creations.length : page.total;
    } catch (error) {
      jobs.fail(error, failureMessage);
    } finally {
      loadingMore = false;
    }
  },

  /** Loads the list for the current view: at start, after a reconnection, on a new view. */
  async refresh(failureMessage: string) {
    const request = ++latestRequest;
    try {
      const fetched = await api.creations(view, failureMessage);
      if (request !== latestRequest) return;
      creations = fetched.creations;
      total = fetched.total;
      loaded = true;
    } catch (error) {
      // Shown where every failed request is shown, at the top of the page.
      if (request === latestRequest) jobs.fail(error, failureMessage);
    }
  },

  /** Changes part of the view and loads the list again. */
  async show(change: Partial<LibraryView>, failureMessage: string) {
    view = { ...view, ...change };
    await this.refresh(failureMessage);
  },

  /** Applies a job that arrived from the event stream. */
  apply(job: Job, failureMessage: string) {
    const next = applyJobToCreations(creations, job, view);
    if (next) {
      creations = next;
      return;
    }
    // A job of a creation that is not listed. In a narrowed view it may simply not match, and
    // only the end of a job can change that (a first model, say): ask for the list again then.
    if (isNarrowed(view)) {
      if (!hasEnded(job.state)) return;
      clearTimeout(pendingRefresh);
      pendingRefresh = setTimeout(() => void this.refresh(failureMessage), REFRESH_DELAY_MS);
      return;
    }
    // In the whole library it is a creation older than the list reaches: fetch it whole.
    if (fetching.has(job.creation)) return;
    fetching.add(job.creation);
    api
      .creation(job.creation, failureMessage)
      .then((creation) => (creations = applyCreation(creations, creation, view)))
      .catch((error: unknown) => jobs.fail(error, failureMessage))
      .finally(() => fetching.delete(job.creation));
  },

  /** Forgets jobs that were deleted. */
  forget(ids: readonly string[]) {
    creations = removeJobsFromCreations(creations, ids);
  }
};
