import type { Job } from '../api/types';
import { animationOf, imageOf, modelOf, rigOf } from '../jobs/inspect';
import {
  ANIMATION_TASK,
  ASSEMBLY_MERGE_TASK,
  CLOTH_TASKS,
  IMAGE_VIEW_TASK,
  EXPORT_TASK,
  IMAGE_TASKS,
  MODEL_REVIEW_TASK,
  MODEL_TASKS,
  RETEXTURE_TASKS,
  RIG_TASK,
  SHAPE_TASK
} from '../jobs/params';
import { clothJobIds, simulationsOf } from './cloth';

export const STAGE_TABS = ['image', 'model', 'rig', 'cloth'] as const;
export type StageTab = (typeof STAGE_TABS)[number];

export function tabOf(job: Job): StageTab {
  if (CLOTH_TASKS.includes(job.task)) return 'cloth';
  if (job.task === RIG_TASK || job.task === ANIMATION_TASK) return 'rig';
  if (MODEL_TASKS.includes(job.task) || job.task === MODEL_REVIEW_TASK) return 'model';
  return 'image';
}

const newest = (a: Job, b: Job) => b.created_at - a.created_at || b.id.localeCompare(a.id);

function ancestors(job: Job, byId: ReadonlyMap<string, Job>): Job[] {
  const seen = new Set<string>();
  const branch: Job[] = [];
  let current: Job | undefined = job;
  while (current && !seen.has(current.id)) {
    seen.add(current.id);
    branch.push(current);
    current = current.parent ? byId.get(current.parent) : undefined;
  }
  return branch;
}

/** One creation, ordered newest first, with parent lookups shared by its projections. */
export function stageLine(selected: Job, jobs: readonly Job[]) {
  const all = jobs.filter((job) => job.creation === selected.creation).sort(newest);
  const byId = new Map(all.map((job) => [job.id, job]));
  // The garments of a character are pictures and models too: only the textile tab shows them.
  const dressing = clothJobIds(all);
  const line = all.filter((job) => !dressing.has(job.id));
  const branch = ancestors(selected, byId);
  const descends = (job: Job, parent: Job) =>
    ancestors(job, byId).some((candidate) => candidate.id === parent.id);

  function related(match: (job: Job) => boolean, from = selected): Job | undefined {
    const matches = line.filter(match);
    const mine = (job: Job) => !dressing.has(job.id) && match(job);
    return (
      (from === selected ? branch : ancestors(from, byId)).find(mine) ??
      matches.find((job) => descends(job, from)) ??
      matches[0]
    );
  }

  const picture = related((job) => IMAGE_TASKS.includes(job.task) && !!imageOf(job));
  const model = related((job) => MODEL_TASKS.includes(job.task) && !!modelOf(job));
  const variant = model && ancestors(model, byId).find((job) => job.task === SHAPE_TASK);
  const variants = line.filter((job) => job.task === SHAPE_TASK).reverse();
  const versions = line
    .filter(
      (job) =>
        job.task === ASSEMBLY_MERGE_TASK ||
        job.id === model?.id ||
        (variant &&
          (job.id === variant.id ||
            ((job.task === EXPORT_TASK || RETEXTURE_TASKS.includes(job.task)) &&
              descends(job, variant))))
    )
    .reverse();
  const models = line
    .filter((job) => MODEL_TASKS.includes(job.task) && job.state === 'succeeded' && !!modelOf(job))
    .reverse();

  // A skeleton belongs to the exact export it was built for. Clips belong to that skeleton.
  const rigs = model
    ? line.filter((job) => job.task === RIG_TASK && descends(job, model)).reverse()
    : [];
  const rig =
    branch.find((job) => job.task === RIG_TASK && !!rigOf(job)) ??
    rigs.findLast((job) => !!rigOf(job));
  const clips = rig
    ? line.filter((job) => job.task === ANIMATION_TASK && descends(job, rig)).reverse()
    : [];

  // The textile tab dresses a rig and its clips, so it needs a rig that succeeded. It opens on
  // the dressing job selected, else on the newest simulation, else on the rig itself.
  const simulations = rig?.state === 'succeeded' ? simulationsOf(clips, all) : [];

  function clothTabJob(): Job | undefined {
    if (!rig || rig.state !== 'succeeded') return undefined;
    if (dressing.has(selected.id) && tabOf(selected) === 'cloth' && selected.state === 'succeeded')
      return selected;
    return simulations.find((job) => job.state === 'succeeded') ?? rig;
  }

  function jobForTab(tab: StageTab): Job | undefined {
    if (tab === 'image' && selected.task !== IMAGE_VIEW_TASK && picture) return picture;
    if (tab === 'rig') return rigTabJob();
    if (tab === 'cloth') return clothTabJob();
    // Reviews open from the score badge. The tab itself returns to its source result.
    return related((job) =>
      tab === 'image' ? IMAGE_TASKS.includes(job.task) : MODEL_TASKS.includes(job.task)
    );
  }

  // The rig tab shows a rig or a clip. A model that has none of its own opens the tab on itself,
  // since that tab is where a model is rigged; so does any model of a creation with no rig yet.
  function rigTabJob(): Job | undefined {
    const found = related((job) => job.task === RIG_TASK || job.task === ANIMATION_TASK);
    if (!model || (found && descends(found, model))) return found;
    return MODEL_TASKS.includes(selected.task) ? model : (found ?? model);
  }

  return {
    all,
    picture,
    model,
    variant,
    variants,
    versions,
    models,
    rig,
    rigs,
    clips,
    simulations,
    jobForTab
  };
}

export function previewOf(job: Job) {
  return animationOf(job) ?? rigOf(job) ?? modelOf(job);
}
