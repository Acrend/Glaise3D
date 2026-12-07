import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { access } from '../state/access.svelte';
import { ApiRequestError, api, retryAfterSeconds } from './client';

const FAILURE = 'Could not reach the server.';

/** Answers every `fetch` with `response`, and keeps what was asked. */
function answer(response: Response | Error) {
  const fetch = vi.fn<typeof globalThis.fetch>(async () => {
    if (response instanceof Error) throw response;
    return response;
  });
  vi.stubGlobal('fetch', fetch);
  return fetch;
}

function apiError(status: number, code: string, message: string, headers: HeadersInit = {}) {
  return new Response(JSON.stringify({ error: { code, message } }), {
    status,
    headers: { 'content-type': 'application/json', ...headers }
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('api.access', () => {
  it('reads whether a token is required and whether this browser is in', async () => {
    const fetch = answer(Response.json({ required: true, granted: false }));
    expect(await api.access(FAILURE)).toEqual({ required: true, granted: false });
    expect(fetch).toHaveBeenCalledWith('/api/v1/access', {});
  });

  it('throws the message of the server, or the fallback when there is none', async () => {
    answer(apiError(500, 'internal', 'internal error, see the server log'));
    await expect(api.access(FAILURE)).rejects.toThrow('internal error, see the server log');
    answer(new TypeError('network down'));
    await expect(api.access(FAILURE)).rejects.toEqual(new ApiRequestError(FAILURE));
  });

  it('keeps the status of a refusal, to tell a name of another host from a lost server', async () => {
    answer(apiError(403, 'forbidden', 'this request names another host than this machine'));
    const refusal = await api.access(FAILURE).catch((error: unknown) => error);
    expect(refusal).toBeInstanceOf(ApiRequestError);
    expect((refusal as ApiRequestError).status).toBe(403);
  });
});

describe('api.enter', () => {
  it('sends the token once and is in on 204', async () => {
    const fetch = answer(new Response(null, { status: 204 }));
    expect(await api.enter('correct-horse-battery', FAILURE)).toEqual({ outcome: 'granted' });
    expect(fetch).toHaveBeenCalledWith('/api/v1/access', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ token: 'correct-horse-battery' })
    });
  });

  it('tells a wrong token from a wait, with the seconds of Retry-After', async () => {
    answer(apiError(401, 'unauthorized', 'wrong access token'));
    expect(await api.enter('guess', FAILURE)).toEqual({ outcome: 'wrong' });
    answer(apiError(429, 'too_many_attempts', 'try again', { 'retry-after': '540' }));
    expect(await api.enter('guess', FAILURE)).toEqual({ outcome: 'waiting', seconds: 540 });
  });

  it('throws on anything else', async () => {
    answer(apiError(403, 'forbidden', 'sent by another site'));
    await expect(api.enter('guess', FAILURE)).rejects.toThrow('sent by another site');
  });
});

describe('api.leave', () => {
  it('asks the control plane to forget the session', async () => {
    const fetch = answer(new Response(null, { status: 204 }));
    await api.leave(FAILURE);
    expect(fetch).toHaveBeenCalledWith('/api/v1/access', { method: 'DELETE' });
  });

  it('throws when the session could not be ended', async () => {
    answer(new TypeError('network down'));
    await expect(api.leave(FAILURE)).rejects.toThrow(FAILURE);
  });
});

describe('a request refused for want of a session', () => {
  beforeEach(() => access.settle({ required: true, granted: true }));

  it('locks the browser', async () => {
    answer(apiError(401, 'unauthorized', 'this request needs a session'));
    const picture = new File([new Uint8Array([0x89])], 'teapot.png');
    await expect(api.importImage(picture, FAILURE)).rejects.toThrow('needs a session');
    expect(access.status).toBe('locked');
  });

  it('is told from other refusals, which leave the session alone', async () => {
    answer(apiError(400, 'invalid_params', 'not a picture'));
    const picture = new File([new Uint8Array([0x00])], 'notes.txt');
    await expect(api.importImage(picture, FAILURE)).rejects.toThrow(FAILURE);
    expect(access.status).toBe('granted');
  });

  it('says in the language of the interface why the file was refused', async () => {
    const REFUSED = 'Ce fichier n’est pas une image.';
    answer(apiError(400, 'invalid_params', 'the file is not a PNG, JPEG or WebP picture'));
    const picture = new File([new Uint8Array([0x00])], 'notes.txt');
    await expect(api.importImage(picture, FAILURE, REFUSED)).rejects.toThrow(REFUSED);
  });
});

describe('api.deleteJob', () => {
  it('says in the language of the interface why a job at work keeps it', async () => {
    const AT_WORK = 'A job reads this result.';
    answer(apiError(409, 'conflict', 'this job, one made from it, or one that reads its files'));
    await expect(api.deleteJob('picture', FAILURE, AT_WORK)).rejects.toEqual(
      new ApiRequestError(AT_WORK)
    );
    answer(apiError(404, 'not_found', 'no such job'));
    await expect(api.deleteJob('picture', FAILURE, AT_WORK)).rejects.toThrow('no such job');
    const fetch = answer(Response.json({ jobs: ['picture'] }));
    expect(await api.deleteJob('picture', FAILURE, AT_WORK)).toEqual(['picture']);
    expect(fetch).toHaveBeenCalledWith('/api/v1/jobs/picture', { method: 'DELETE' });
  });
});

describe('retryAfterSeconds', () => {
  it('reads whole seconds and falls back to the window of ten minutes', () => {
    expect(retryAfterSeconds('75')).toBe(75);
    expect(retryAfterSeconds(null)).toBe(600);
    expect(retryAfterSeconds('')).toBe(600);
    expect(retryAfterSeconds('soon')).toBe(600);
    expect(retryAfterSeconds('0')).toBe(600);
  });
});
