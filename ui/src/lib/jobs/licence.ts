// The licence of a result is that of its line (ADR 0021, decision 9): a clip made from a rig made
// from a picture is as restricted as the most restricted model among the three.
import type { CommercialUse, Job, ModelDescriptor, WorkerInfo } from '../api/types';
import { modelUsedBy } from './inspect';

const SEVERITY: Record<CommercialUse, number> = { allowed: 0, conditional: 1, forbidden: 2 };

export interface LineLicence {
  use: CommercialUse;
  /** The model that imposes it, and the job of the line that used it. */
  model: ModelDescriptor;
  from: Job;
}

/**
 * The most restrictive `commercial_use` among the models of `job` and of the jobs it descends
 * from, found through `parent` among `jobs`. When two models are equally strict the one nearest
 * to `job` is named. A job whose model is unknown (an imported picture, a worker that left)
 * adds no restriction; null when no model of the line is known at all.
 */
export function lineLicence(
  job: Job,
  jobs: readonly Job[],
  workers: readonly WorkerInfo[]
): LineLicence | null {
  let strictest: LineLicence | null = null;
  let current: Job | undefined = job;
  // A line is a few jobs long; the bound only guards against a loop in bad data.
  for (let depth = 0; current && depth < 16; depth++) {
    const model = modelUsedBy(current, workers);
    const use = model?.licence.commercial_use;
    if (model && use && (!strictest || SEVERITY[use] > SEVERITY[strictest.use])) {
      strictest = { use, model, from: current };
    }
    const parent: string | null | undefined = current.parent;
    current = parent ? jobs.find((candidate) => candidate.id === parent) : undefined;
  }
  return strictest;
}
