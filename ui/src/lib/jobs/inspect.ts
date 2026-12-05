// Small read-only questions about a job, shared by the history, the stage and the identity card.
import { EXPORT_TASK } from './params';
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

/** The model a job used, read from its worker's manifest: `task.model` then `models[]`. */
export function modelUsedBy(job: Job, workers: readonly WorkerInfo[]): ModelDescriptor | undefined {
  const manifest = workers.find((worker) => worker.name === job.worker)?.manifest;
  const modelId = manifest?.tasks.find((task) => task.name === job.task)?.model;
  return manifest?.models.find((model) => model.id === modelId);
}
