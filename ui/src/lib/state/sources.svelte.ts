// The jobs a result was made from are not always known here: the pieces of an assembled
// character live in other creations, which the library did not hand over with this one. They
// are fetched one by one when a result that names them is shown, so that its licence counts
// their models (ADR 0021, decision 9).
import { SvelteSet } from 'svelte/reactivity';
import { api } from '../api/client';
import type { Job } from '../api/types';
import { resultUse, type ResultUse } from '../jobs/licence';
import { jobs } from './jobs.svelte';
import { system } from './system.svelte';

/** Requests under way or answered, so that one job is not asked for twice. */
const asked = new Set<string>();
/** The jobs that cannot be had: deleted, or the request failed. */
const lost = new SvelteSet<string>();

export const sources = {
  /** Fetches the jobs named by `ids` and makes them known to the studio. */
  load(ids: readonly string[], failureMessage: string) {
    for (const id of ids) {
      if (asked.has(id)) continue;
      asked.add(id);
      void api
        .job(id, failureMessage)
        .then((found) => {
          if (found) jobs.show([found], undefined);
          // The list refuses a job deleted in this session: it is as lost as one the server
          // no longer has.
          if (jobs.list.some((job) => job.id === id)) lost.delete(id);
          else lost.add(id);
        })
        .catch(() => {
          lost.add(id);
          // A failure may pass: showing a result that names this job again asks again.
          asked.delete(id);
        });
    }
  },

  /** What to say about the use of the result of `job`, with what is known at this moment. */
  useOf(job: Job): ResultUse {
    return resultUse(job, jobs.list, system.workers, lost);
  }
};
