import createClient from 'openapi-fetch';
import type { LibraryView } from '../library/creations';
import { access } from '../state/access.svelte';
import type { paths } from './schema';
import type {
  AccessState,
  Creation,
  Engines,
  HuggingFaceState,
  Job,
  MemoryNeed,
  Step,
  SystemInfo,
  TaskInfo,
  WorkerInfo
} from './types';

// The interface is served by the control plane (or proxied to it in development),
// so every request is same-origin.
const client = createClient<paths>({ baseUrl: '' });

/** Prefix of the files the control plane serves from its data directory. */
const FILES_PREFIX = '/api/v1/files/';
/** The routes of the access gate, served without a session. */
const ACCESS_URL = '/api/v1/access';
/** How long the control plane counts a wrong token: the wait when it does not say. */
const ATTEMPT_WINDOW_SECONDS = 600;

/** A request the control plane refused, or that never reached it. */
export class ApiRequestError extends Error {
  /** The HTTP status of the refusal; absent when the request never reached the control plane. */
  readonly status: number | undefined;

  constructor(message: string, status?: number) {
    super(message);
    this.status = status;
  }
}

/** Turns an openapi-fetch result into its data, or throws an error that people can read. */
async function unwrap<T>(
  request: Promise<{ data?: T; error?: unknown; response?: Response }>,
  fallbackMessage: string
): Promise<T> {
  let result: { data?: T; error?: unknown; response?: Response };
  try {
    result = await request;
  } catch {
    throw new ApiRequestError(fallbackMessage);
  }
  if (result.data === undefined) {
    noticeLostSession(result.response?.status, result.error);
    throw new ApiRequestError(errorMessage(result.error) ?? fallbackMessage);
  }
  return result.data;
}

/** A refusal for want of a session means this browser must give the token again. */
function noticeLostSession(status: number | undefined, body: unknown) {
  if (status === 401 && errorCode(body) === 'unauthorized') access.lock();
}

/** Reads `error.message` from an `ApiError` body, whatever else the body holds. */
export function errorMessage(body: unknown): string | undefined {
  if (typeof body !== 'object' || body === null || !('error' in body)) return undefined;
  const { error } = body;
  if (typeof error !== 'object' || error === null || !('message' in error)) return undefined;
  return typeof error.message === 'string' ? error.message : undefined;
}

/** Reads `error.code` from an `ApiError` body. */
function errorCode(body: unknown): string | undefined {
  if (typeof body !== 'object' || body === null || !('error' in body)) return undefined;
  const { error } = body;
  if (typeof error !== 'object' || error === null || !('code' in error)) return undefined;
  return typeof error.code === 'string' ? error.code : undefined;
}

/** The seconds a `Retry-After` header asks to wait; the whole window when it says nothing usable. */
export function retryAfterSeconds(header: string | null): number {
  const seconds = Number(header);
  return header !== null && Number.isInteger(seconds) && seconds > 0
    ? seconds
    : ATTEMPT_WINDOW_SECONDS;
}

/** What giving the token came to. */
export type Entry =
  { outcome: 'granted' } | { outcome: 'wrong' } | { outcome: 'waiting'; seconds: number };

/** A plain `fetch` that turns a network failure into an error people can read. */
async function send(url: string, init: RequestInit, fallbackMessage: string): Promise<Response> {
  try {
    return await fetch(url, init);
  } catch {
    throw new ApiRequestError(fallbackMessage);
  }
}

/** The body of an answer, if it is JSON; a proxy in between could answer anything. */
function bodyOf(response: Response): Promise<unknown> {
  return response.json().catch(() => undefined);
}

// The three routes of the gate use a plain `fetch`: their answers say what they mean through the
// status and its headers (204, 401, `Retry-After`), not through a typed body.

/** Whether a token is required, and whether this browser has a session. */
async function accessState(fallbackMessage: string): Promise<AccessState> {
  const response = await send(ACCESS_URL, {}, fallbackMessage);
  const body = await bodyOf(response);
  if (!response.ok || typeof body !== 'object' || body === null || !('required' in body))
    throw new ApiRequestError(errorMessage(body) ?? fallbackMessage, response.status);
  return body as AccessState;
}

/** Gives the access token. The session it opens is a cookie the browser keeps by itself. */
async function enter(token: string, fallbackMessage: string): Promise<Entry> {
  const response = await send(
    ACCESS_URL,
    {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ token })
    },
    fallbackMessage
  );
  if (response.ok) return { outcome: 'granted' };
  if (response.status === 429)
    return { outcome: 'waiting', seconds: retryAfterSeconds(response.headers.get('retry-after')) };
  const body = await bodyOf(response);
  if (response.status === 401 && errorCode(body) === 'unauthorized') return { outcome: 'wrong' };
  throw new ApiRequestError(errorMessage(body) ?? fallbackMessage);
}

/** Ends the session of this browser. Only the control plane can forget its cookie. */
async function leave(fallbackMessage: string): Promise<void> {
  const response = await send(ACCESS_URL, { method: 'DELETE' }, fallbackMessage);
  if (!response.ok)
    throw new ApiRequestError(errorMessage(await bodyOf(response)) ?? fallbackMessage);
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
/**
 * Sends a picture of the user. A refusal of the file itself (400: not a picture, 413: too large)
 * gets `refusedMessage`, in the language of the interface: the server's reason is in English.
 */
async function importImage(
  file: File,
  fallbackMessage: string,
  refusedMessage = fallbackMessage
): Promise<Job> {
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
  // The body is JSON for a job and for an `ApiError`.
  const body = await bodyOf(response);
  if (!response.ok) {
    noticeLostSession(response.status, body);
    if (
      (response.status === 400 || response.status === 413) &&
      errorCode(body) === 'invalid_params'
    )
      throw new ApiRequestError(refusedMessage);
    throw new ApiRequestError(errorMessage(body) ?? fallbackMessage);
  }
  return body as Job;
}

/**
 * Deletes a job and every job made from it. Answers the identifiers of what is gone. A refusal
 * because a job is at work (409) gets `atWorkMessage`: the server's reason is in English.
 */
async function deleteJob(
  id: string,
  fallbackMessage: string,
  atWorkMessage: string
): Promise<string[]> {
  const url = `/api/v1/jobs/${encodeURIComponent(id)}`;
  const response = await send(url, { method: 'DELETE' }, fallbackMessage);
  const body = await bodyOf(response);
  if (response.status === 409) throw new ApiRequestError(atWorkMessage);
  if (!response.ok || typeof body !== 'object' || body === null || !('jobs' in body)) {
    noticeLostSession(response.status, body);
    throw new ApiRequestError(errorMessage(body) ?? fallbackMessage);
  }
  return (body as { jobs: string[] }).jobs;
}

export const api = {
  access: accessState,
  enter,
  leave,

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

  installEngine: (worker: string, failure: string) =>
    unwrap<Engines>(
      client.POST('/api/v1/engines/{worker}/install', { params: { path: { worker } } }),
      failure
    ),

  deleteEngine: (worker: string, failure: string) =>
    unwrap<Engines>(
      client.DELETE('/api/v1/engines/{worker}', { params: { path: { worker } } }),
      failure
    ),

  huggingFace: (failure: string) =>
    unwrap<HuggingFaceState>(client.GET('/api/v1/settings/hugging-face'), failure),

  setHuggingFaceToken: (token: string, failure: string) =>
    unwrap<HuggingFaceState>(
      client.PUT('/api/v1/settings/hugging-face', { body: { token } }),
      failure
    ),

  removeHuggingFaceToken: (failure: string) =>
    unwrap<HuggingFaceState>(client.DELETE('/api/v1/settings/hugging-face'), failure),

  tasks: async (failure: string): Promise<TaskInfo[]> =>
    (await unwrap(client.GET('/api/v1/tasks'), failure)).tasks,

  jobs: async (failure: string): Promise<Job[]> =>
    (await unwrap(client.GET('/api/v1/jobs'), failure)).jobs,

  /** `attachTo` puts a job that names no file of another job in that job's creation. */
  createJob: (
    task: string,
    params: Record<string, unknown>,
    failure: string,
    then?: Step[],
    attachTo?: string
  ) =>
    unwrap<Job>(
      client.POST('/api/v1/jobs', {
        body: {
          task,
          params,
          ...(then?.length && { then }),
          ...(attachTo && { attach_to: attachTo })
        }
      }),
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

  deleteJob,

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
