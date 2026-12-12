// The stage shows the tab of the selected job: a picture, a 3D model, a rig and its clips, or the
// clothes of a rig. Two exceptions: a model is rigged from the Rig and animation tab, so that tab
// can open on a model that has no rig yet; and the Textile animation tab opens on the rig it
// dresses until there is a garment or a simulation to show. This remembers which job a tab was
// opened on; selecting any other job gives the tab of that job's task again.
import type { Job } from '../api/types';
import { tabOf, type StageTab } from '../stage/line';

let opened = $state<{ id: string; tab: StageTab }>();

export const stageTab = {
  /** The tab that shows `job`. */
  of(job: Job): StageTab {
    return job.id === opened?.id ? opened.tab : tabOf(job);
  },

  /** Records that `tab` was opened on `job`, which is now the selected job. */
  open(tab: StageTab, job: Job) {
    opened = tabOf(job) !== tab ? { id: job.id, tab } : undefined;
  },

  /** Forgets the job a tab was opened on, unless it is still `selected`. */
  follow(selected: Job | undefined) {
    if (selected?.id !== opened?.id) opened = undefined;
  }
};
