// The licence of a result is that of its line (ADR 0021, decision 9): a clip made from a rig made
// from a picture is as restricted as the most restricted model among the three. An assembled
// character has more than one line: each of its pieces was drawn and shaped in a creation of its
// own, and those models count as much as the ones above it.
import type { CommercialUse, Job, ModelDescriptor, WorkerInfo } from '../api/types';
import { SECONDARY_PARAMETERS } from '../models/choices';
import { modelUsedBy } from './inspect';

const SEVERITY: Record<CommercialUse, number> = { allowed: 0, conditional: 1, forbidden: 2 };

/** A file a job made is stored under the identifier of that job. */
const JOB_FILE = /^jobs\/([^/]+)\//;

/**
 * The most jobs one result is read from. Twelve pieces, each a picture and a model, a block and
 * the line above come to about thirty; the bound only guards against a loop in bad data.
 */
const MOST_JOBS = 128;

export interface LineLicence {
  use: CommercialUse;
  /** The model that imposes it, and the job that used it. */
  model: ModelDescriptor;
  from: Job;
}

/** What the interface may say about the use of a result. */
export interface ResultUse {
  /** The strictest licence found; null when none is known or when claiming it would mislead. */
  licence: LineLicence | null;
  /** The jobs the result was made from that are not known here: to load. */
  unknown: string[];
  /** A job the result was made from cannot be had: a stricter model may be missing. */
  unsure: boolean;
  /** Every known model the result was made from, once each: strictest first, then nearest. */
  models: ModelDescriptor[];
}

function jobOfFile(path: unknown): string | undefined {
  return typeof path === 'string' ? JOB_FILE.exec(path)?.[1] : undefined;
}

/**
 * The jobs whose files an assembly job reads: the picture of the character, its block model and,
 * for each piece, its 3D model and its cut-out picture. They belong to other creations, so
 * `parent` does not lead to them. Empty for any other job.
 */
export function assemblySources(job: Job): string[] {
  if (!job.task.startsWith('assembly.')) return [];
  const { master, master_cutout, block, pieces } = job.params as Record<string, unknown>;
  const files: unknown[] = [master, master_cutout, block];
  if (Array.isArray(pieces)) {
    for (const piece of pieces as unknown[]) {
      if (typeof piece !== 'object' || piece === null) continue;
      const { model, cutout } = piece as Record<string, unknown>;
      files.push(model, cutout);
    }
  }
  const ids = files.map(jobOfFile).filter((id): id is string => id !== undefined);
  return [...new Set(ids)];
}

/**
 * The models one job ran: its own and the tools its parameters name (the background remover and
 * the rasteriser of a shape job). A tool counts as much as the main model: RMBG-2.0 and
 * nvdiffrast forbid commercial use.
 */
function modelsOf(job: Job, workers: readonly WorkerInfo[]): ModelDescriptor[] {
  const offered = workers.find(({ name }) => name === job.worker)?.manifest?.models;
  const used = [
    modelUsedBy(job, workers),
    ...SECONDARY_PARAMETERS.map(({ name }) => {
      const id = job.params[name];
      return typeof id === 'string' ? offered?.find((model) => model.id === id) : undefined;
    })
  ];
  return used.filter((model): model is ModelDescriptor => model !== undefined);
}

/**
 * Everything a result was made from, nearest first: the job, the jobs it descends from through
 * `parent`, the jobs an assembly took its files from, and what those descend from in turn.
 * `unknown` lists the ones that are named but are not among `jobs`.
 */
function madeFrom(job: Job, jobs: readonly Job[]): { known: Job[]; unknown: string[] } {
  const byId = new Map(jobs.map((candidate) => [candidate.id, candidate]));
  const seen = new Set([job.id]);
  const known = [job];
  const unknown: string[] = [];
  // `known` grows while it is read: a breadth-first walk, so that the nearest jobs come first.
  for (const current of known) {
    if (seen.size >= MOST_JOBS) break;
    for (const id of [current.parent, ...assemblySources(current)]) {
      if (!id || seen.has(id)) continue;
      seen.add(id);
      const found = byId.get(id);
      if (found) known.push(found);
      else unknown.push(id);
    }
  }
  return { known, unknown };
}

/**
 * The most restrictive `commercial_use` among the models of `job` and of every job it was made
 * from, found among `jobs`: its ancestors through `parent` and, under an assembly, the jobs that
 * made the pieces and the block. Each job contributes its main model and any secondary models
 * named in its parameters. Ties go to the nearest job, then to its main model.
 */
export function lineLicence(
  job: Job,
  jobs: readonly Job[],
  workers: readonly WorkerInfo[]
): LineLicence | null {
  let strictest: LineLicence | null = null;
  for (const current of madeFrom(job, jobs).known) {
    for (const model of modelsOf(current, workers)) {
      const use = model.licence.commercial_use;
      if (!strictest || SEVERITY[use] > SEVERITY[strictest.use]) {
        strictest = { use, model, from: current };
      }
    }
  }
  return strictest;
}

/**
 * Every model of `job` and of the jobs it was made from that is known, once each, the strictest
 * first and, among equally strict ones, the nearest to `job` first. They are what the licence of
 * the result is read from, so the interface lists them under it.
 */
export function lineModels(
  job: Job,
  jobs: readonly Job[],
  workers: readonly WorkerInfo[]
): ModelDescriptor[] {
  const found = new Map<string, ModelDescriptor>();
  for (const current of madeFrom(job, jobs).known) {
    for (const model of modelsOf(current, workers)) {
      if (!found.has(model.id)) found.set(model.id, model);
    }
  }
  // A stable sort: equally strict models keep the nearest-first order of the walk.
  return [...found.values()].sort(
    (a, b) => SEVERITY[b.licence.commercial_use] - SEVERITY[a.licence.commercial_use]
  );
}

/**
 * The models offered by `workers` that do the work of `model` (they share its role) under a
 * licence that allows more: the way to lift the restriction it imposes is to make that step
 * again with one of them. Empty when the model has no role or nothing freer exists.
 */
export function freerModels(
  model: ModelDescriptor,
  workers: readonly WorkerInfo[]
): ModelDescriptor[] {
  if (!model.role) return [];
  const limit = SEVERITY[model.licence.commercial_use];
  const found = new Map<string, ModelDescriptor>();
  for (const { manifest } of workers) {
    for (const candidate of manifest?.models ?? []) {
      if (candidate.role !== model.role || found.has(candidate.id)) continue;
      if (SEVERITY[candidate.licence.commercial_use] < limit) found.set(candidate.id, candidate);
    }
  }
  return [...found.values()];
}

/**
 * The licence to show for `job`, and how sure it is. `lost` holds the jobs that could not be
 * fetched (the creation of a piece was deleted). While a job the result was made from is not
 * known, "allowed" is not claimed: the model that is missing may be the one that restricts.
 * "Forbidden" cannot get stricter and "conditions apply" stays true at least, so both are kept.
 */
export function resultUse(
  job: Job,
  jobs: readonly Job[],
  workers: readonly WorkerInfo[],
  lost: ReadonlySet<string>
): ResultUse {
  const licence = lineLicence(job, jobs, workers);
  const { unknown } = madeFrom(job, jobs);
  const open = unknown.length > 0 && licence?.use !== 'forbidden';
  return {
    licence: open && licence?.use === 'allowed' ? null : licence,
    unknown,
    unsure: open && unknown.some((id) => lost.has(id)),
    models: lineModels(job, jobs, workers)
  };
}
