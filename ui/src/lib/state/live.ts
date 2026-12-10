import { api } from '../api/client';
import { openEventStream } from '../api/events';
import { access } from './access.svelte';
import { jobs } from './jobs.svelte';
import { t } from './language.svelte';
import { library } from './library.svelte';
import { system } from './system.svelte';

/**
 * Loads the data and keeps it current through the event stream.
 * Returns a function that stops everything.
 */
export function startLive(): () => void {
  const report = (error: unknown) => jobs.fail(error, t('errorLoad'));
  // A failure seen before the browser was locked is no news once it is back in.
  jobs.clearFailure();

  let lastOffers = '';
  system.load(t('errorLoad')).catch(report);

  return openEventStream({
    onOpen() {
      system.setConnected(true);
      // Events sent while the stream was down are not replayed: fetch the list again.
      system.load(t('errorLoad')).catch(report);
      jobs.refresh(t('errorLoad')).catch(report);
      void library.refresh(t('errorLoad'));
    },
    onLost() {
      system.setConnected(false);
      // The stream itself is refused once the session is gone (a restart of the control plane
      // ends them all): ask whether this browser is still in. A server that does not answer
      // is only down, and the stream keeps trying.
      if (access.required) {
        api
          .access(t('errorLoad'))
          .then((state) => {
            if (!state.granted) access.lock();
          })
          .catch(() => {});
      }
    },
    onJob(job) {
      jobs.apply(job);
      library.apply(job, t('errorLoad'));
    },
    onDeleted(ids) {
      jobs.forget(ids);
      library.forget(ids);
    },
    onEngines(engines) {
      system.setEngines(engines);
    },
    onWorkers(workers) {
      const offers = JSON.stringify(workers.map((worker) => worker.manifest));
      system.setWorkers(workers);
      system.refreshInfo(t('errorLoad')).catch(report);
      if (offers !== lastOffers) {
        lastOffers = offers;
        system.refreshTasks(t('errorLoad')).catch(report);
      }
    }
  });
}
