import { openEventStream } from '../api/events';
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
    onLost: () => system.setConnected(false),
    onJob(job) {
      jobs.apply(job);
      library.apply(job, t('errorLoad'));
    },
    onDeleted(ids) {
      jobs.forget(ids);
      library.forget(ids);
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
