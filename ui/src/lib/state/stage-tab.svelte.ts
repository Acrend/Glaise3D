// The stage shows the tab of the selected job: a picture, a 3D model, or a rig and its clips.
// One exception: a model is rigged from the Rig and animation tab, so that tab can open on a
// model that has no rig yet. This remembers which model it was opened on; selecting any other
// job gives the tab of that job's task again.
import type { Job } from '../api/types';
import { tabOf, type StageTab } from '../stage/line';

let rigFor = $state<string>();

export const stageTab = {
  /** The tab that shows `job`. */
  of(job: Job): StageTab {
    return job.id === rigFor ? 'rig' : tabOf(job);
  },

  /** Records that `tab` was opened on `job`, which is now the selected job. */
  open(tab: StageTab, job: Job) {
    rigFor = tab === 'rig' && tabOf(job) !== 'rig' ? job.id : undefined;
  },

  /** Forgets the model the rig tab was opened on, unless it is still `selected`. */
  follow(selected: Job | undefined) {
    if (selected?.id !== rigFor) rigFor = undefined;
  }
};
