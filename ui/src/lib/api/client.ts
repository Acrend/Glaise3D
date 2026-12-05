import createClient from 'openapi-fetch';
import type { LibraryView } from '../library/creations';
import type { paths } from './schema';
import type { Creation, Job, MemoryNeed, Step, SystemInfo, TaskInfo, WorkerInfo } from './types';

// The interface is served by the control plane (or proxied to it in development),
// so every request is same-origin.
const client = createClient<paths>({ baseUrl: '' });

/** Prefix of the files the control plane serves from its data directory. */
const FILES_PREFIX = '/api/v1/files/';

/** A request the control plane refused, or that never reached it. */
export class ApiRequestError extends Error {}

/** Turns an openapi-fetch result into its data, or throws an error that people can read. */
async function unwrap<T>(
  request: Promise<{ data?: T; error?: unknown }>,
  fallbackMessage: string
): Promise<T> {
  let result: { data?: T; error?: unknown };
  try {
    result = await request;
  } catch {
    throw new ApiRequestError(fallbackMessage);
  }
  if (result.data === undefined)
    throw new ApiRequestError(errorMessage(result.error) ?? fallbackMessage);
  return result.data;
}

/** Reads `error.message` from an `ApiError` body, whatever else the body holds. */
export function errorMessage(body: unknown): string | undefined {
  if (typeof body !== 'object' || body === null || !('error' in body)) return undefined;
  const { error } = body;
  if (typeof error !== 'object' || error === null || !('message' in error)) return undefined;
  return typeof error.message === 'string' ? error.message : undefined;
}

/** URL of a file produced by a job; `path` is an artefact path, relative to the data directory. */
export function fileUrl(path: string): string {
  return FILES_PREFIX + path.split('/').map(encodeURIComponent).join('/');
}

/**
 * Sends a picture file to the control plane, which turns it into a finished `image.import` job.
 *
 * This is a plain `fetch` rather than the typed client: the generated type of the body is
 * `number[]`, which cannot hold a `File`, and a `File` sent as it is streams from the disk.
 */
async function importImage(file: File, fallbackMessage: string): Promise<Job> {
  let response: Response;
  try {
    response = await fetch(`/api/v1/imports/image?name=${encodeURIComponent(file.name)}`, {
      method: 'POST',
      headers: { 'content-type': 'application/octet-stream' },
      body: file
    });
  } catch {
    throw new ApiRequestError(fallbackMessage);
  }
  // The body is JSON for a job and for an `ApiError`; a proxy in between could answer anything.
  const body: unknown = await response.json().catch(() => undefined);
  if (!response.ok) throw new ApiRequestError(errorMessage(body) ?? fallbackMessage);
  return body as Job;
}

export const api = {
  system: (failure: string) => unwrap<SystemInfo>(client.GET('/api/v1/system'), failure),

  chooseBudget: (budget: MemoryNeed | null, failure: string) =>
    unwrap<SystemInfo>(client.PUT('/api/v1/system/budget', { body: { budget } }), failure),

  park: (name: string, failure: string) =>
    unwrap<WorkerInfo>(
      client.POST('/api/v1/workers/{name}/park', { params: { path: { name } } }),
      failure
    ),

  unload: (name: string, failure: string) =>
    unwrap<WorkerInfo>(
      client.POST('/api/v1/workers/{name}/unload', { params: { path: { name } } }),
      failure
    ),

  downloadModel: (id: string, failure: string) =>
    unwrap<WorkerInfo>(
      client.POST('/api/v1/models/{id}/download', { params: { path: { id } } }),
      failure
    ),

  deleteModel: (id: string, failure: string) =>
    unwrap<WorkerInfo>(
      client.DELETE('/api/v1/models/{id}/files', { params: { path: { id } } }),
      failure
    ),

  tasks: async (failure: string): Promise<TaskInfo[]> =>
    (await unwrap(client.GET('/api/v1/tasks'), failure)).tasks,

  jobs: async (failure: string): Promise<Job[]> =>
    (await unwrap(client.GET('/api/v1/jobs'), failure)).jobs,

  createJob: (task: string, params: Record<string, unknown>, failure: string, then?: Step[]) =>
    unwrap<Job>(
      client.POST('/api/v1/jobs', { body: { task, params, ...(then?.length && { then }) } }),
      failure
    ),

  importImage,

  async job(id: string, failure: string): Promise<Job | null> {
    const request = client.GET('/api/v1/jobs/{id}', { params: { path: { id } } });
    return unwrap(
      request.then((result) => (result.response.status === 404 ? { data: null } : result)),
      failure
    );
  },

  derived: async (source: string, failure: string): Promise<Creation[]> =>
    (
      await unwrap(
        client.GET('/api/v1/creations', {
          params: { query: { source, limit: 500 } }
        }),
        failure
      )
    ).creations,

  prototypeLibrary: (failure: string) => unwrap(client.GET('/api/v1/imports/prototype'), failure),

  importPrototype: (limit: number, failure: string) =>
    unwrap(client.POST('/api/v1/imports/prototype', { body: { limit } }), failure),

  cancelJob: (id: string, failure: string) =>
    unwrap<Job>(client.POST('/api/v1/jobs/{id}/cancel', { params: { path: { id } } }), failure),

  /** Deletes a job and every job made from it. Answers the identifiers of what is gone. */
  deleteJob: async (id: string, failure: string): Promise<string[]> =>
    (await unwrap(client.DELETE('/api/v1/jobs/{id}', { params: { path: { id } } }), failure)).jobs,

  /** The library as a view asks for it: searched, filtered and ordered by the server. */
  /** One page of the library, from `offset` on, with how many creations the view holds. */
  creations: async (
    view: LibraryView,
    failure: string,
    offset = 0
  ): Promise<{ creations: Creation[]; total: number }> => {
    const query = {
      ...(view.search.trim() === '' ? {} : { search: view.search.trim() }),
      ...(view.picture === 'all' ? {} : { picture: view.picture }),
      ...(view.models === 'all' ? {} : { models: view.models }),
      sort: view.order,
      ...(offset > 0 && { offset })
    };
    const page = await unwrap(client.GET('/api/v1/creations', { params: { query } }), failure);
    return { creations: page.creations, total: page.total ?? page.creations.length };
  },

  creation: (id: string, failure: string) =>
    unwrap<Creation>(client.GET('/api/v1/creations/{id}', { params: { path: { id } } }), failure)
};
