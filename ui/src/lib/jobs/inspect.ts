// Small read-only questions about a job, shared by the history, the stage and the identity card.
import { EXPORT_TASK, RIG_TASK, TOPOLOGY_PREPARE_TASK } from './params';
import type { Artefact, Job, ModelDescriptor, WorkerInfo } from '../api/types';

/** The prompt of an image job, if its parameters carry one. */
export function jobPrompt(job: Job): string | null {
  const { prompt } = job.params as { prompt?: unknown };
  return typeof prompt === 'string' && prompt.trim() !== '' ? prompt.trim() : null;
}

/** The name the file of an imported picture had on the user's machine. */
export function jobFileName(job: Job): string | null {
  const { file_name: name } = job.params as { file_name?: unknown };
  return typeof name === 'string' && name.trim() !== '' ? name.trim() : null;
}

type Metadata = Record<string, unknown> | null | undefined;

function count(value: unknown): number | undefined {
  return typeof value === 'number' ? value : undefined;
}

/**
 * The number of faces of a 3D model. The shape worker reports `face_count`; the assembly worker,
 * which merges the pieces of a character, reports `faces`.
 */
export function faceCountOf(metadata: Metadata): number | undefined {
  return count(metadata?.face_count) ?? count(metadata?.faces);
}

/** The number of vertices of a 3D model: `vertex_count`, or `vertices` for an assembly. */
export function vertexCountOf(metadata: Metadata): number | undefined {
  return count(metadata?.vertex_count) ?? count(metadata?.vertices);
}

/** The artefacts of a succeeded job; empty before that. */
export function artefactsOf(job: Job): Artefact[] {
  return job.result?.artefacts ?? [];
}

/** The artefact with the given role, or else the first one whose media type starts with `mediaPrefix`. */
export function findArtefact(job: Job, role: string, mediaPrefix: string): Artefact | undefined {
  const artefacts = artefactsOf(job);
  return (
    artefacts.find((artefact) => artefact.role === role) ??
    artefacts.find((artefact) => artefact.media_type.startsWith(mediaPrefix))
  );
}

export const imageOf = (job: Job) => findArtefact(job, 'image', 'image/');
export const modelOf = (job: Job) => findArtefact(job, 'model', 'model/');
/** The board that shows a 3D model from several sides. No fallback: a model job has other pictures. */
export const viewsOf = (job: Job) => artefactsOf(job).find((artefact) => artefact.role === 'views');

/**
 * Rig, clip and FBX are found by role only. `modelOf` falls back on the media type, which a rig
 * and a clip share with a model: it cannot tell the kinds of job apart.
 */
export const artByRole = (job: Job, role: string) =>
  artefactsOf(job).find((artefact) => artefact.role === role);
export const rigOf = (job: Job) => artByRole(job, 'rig');
export const animationOf = (job: Job) => artByRole(job, 'animation');
export const fbxOf = (job: Job) => artByRole(job, 'fbx');

/**
 * The path of the latent a 3D model can be exported from again: the latent artefact that a
 * generation kept, or the one an export started from. Undefined when the worker kept none.
 */
export function latentOf(job: Job): string | undefined {
  if (job.task === EXPORT_TASK) {
    const { latent } = job.params as { latent?: unknown };
    return typeof latent === 'string' && latent !== '' ? latent : undefined;
  }
  return artefactsOf(job).find((artefact) => artefact.role === 'latent')?.path;
}

/**
 * The job that produced the image a 3D job started from, found through the image path.
 * It gives a 3D job a recognisable name (the prompt of its image).
 */
export function sourceJobOf(job: Job, jobs: readonly Job[]): Job | undefined {
  const { image } = job.params as { image?: unknown };
  if (typeof image !== 'string') return undefined;
  return jobs.find((candidate) => imageOf(candidate)?.path === image);
}

/**
 * The picture a 3D model was made from, with what that picture was asked to show when a prompt
 * made it. An export names a latent, not a picture: the answer is then read from the generation
 * it descends from. Null when no job up the line among `jobs` names a picture.
 */
export function referenceOf(
  job: Job,
  jobs: readonly Job[]
): { image: string; request: string | null } | null {
  let current: Job | undefined = job;
  // A line is a few jobs long; the bound only guards against a loop in bad data.
  for (let depth = 0; current && depth < 16; depth++) {
    const { image } = current.params as { image?: unknown };
    if (typeof image === 'string') {
      const source = sourceJobOf(current, jobs);
      return { image, request: source ? jobPrompt(source) : null };
    }
    const parent: string | null | undefined = current.parent;
    current = parent ? jobs.find((candidate) => candidate.id === parent) : undefined;
  }
  return null;
}

export function jobModelId(job: Job): string | undefined {
  const { model, source_model } = job.params;
  if (typeof model !== 'string') return undefined;
  // The preparation of a head study names the file it studies in `model`.
  if (job.task === TOPOLOGY_PREPARE_TASK) return undefined;
  // Old rig jobs put the source GLB path in the field now used to choose a rigger.
  if (
    job.task === RIG_TASK &&
    source_model === undefined &&
    (model.includes('/') || /\.glb$/i.test(model))
  )
    return undefined;
  return model;
}

/** The model a job used, with the original default for jobs queued without a choice. */
export function modelUsedBy(job: Job, workers: readonly WorkerInfo[]): ModelDescriptor | undefined {
  const manifest = workers.find((worker) => worker.name === job.worker)?.manifest;
  const modelId = jobModelId(job) ?? manifest?.tasks.find((task) => task.name === job.task)?.model;
  return manifest?.models.find((model) => model.id === modelId);
}

/**
 * The model a task would use, read from the manifest of the worker that offers it. For a job
 * that was never made (the form of a task) there is no job to ask `modelUsedBy` about.
 */
export function modelOfTask(
  taskName: string,
  workers: readonly WorkerInfo[]
): ModelDescriptor | undefined {
  for (const { manifest } of workers) {
    const task = manifest?.tasks.find((candidate) => candidate.name === taskName);
    if (task) return manifest?.models.find((model) => model.id === task.model);
  }
  return undefined;
}

/** The job whose 3D model file (role `model`) is at `path`: what a rig was made from. */
export function modelJobAt(path: unknown, jobs: readonly Job[]): Job | undefined {
  if (typeof path !== 'string') return undefined;
  return jobs.find((candidate) => artByRole(candidate, 'model')?.path === path);
}
