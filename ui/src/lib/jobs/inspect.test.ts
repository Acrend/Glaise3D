import { describe, expect, it } from 'vitest';
import type { Job, WorkerInfo } from '../api/types';
import {
  imageOf,
  jobFileName,
  jobPrompt,
  latentOf,
  modelOf,
  modelUsedBy,
  referenceOf,
  sourceJobOf,
  viewsOf
} from './inspect';

function job(overrides: Partial<Job>): Job {
  return {
    id: 'j',
    task: 'image.generate',
    params: {},
    state: 'succeeded',
    worker: 'image',
    created_at: 1,
    creation: 'j',
    ...overrides
  };
}

const image = { role: 'image', path: 'jobs/a/image.svg', media_type: 'image/svg+xml', bytes: 10 };
const model = {
  role: 'model',
  path: 'jobs/b/model.glb',
  media_type: 'model/gltf-binary',
  bytes: 20
};

describe('jobPrompt', () => {
  it('returns the trimmed prompt', () => {
    expect(jobPrompt(job({ params: { prompt: ' a vase ' } }))).toBe('a vase');
  });

  it('returns null when there is none', () => {
    expect(jobPrompt(job({ params: { prompt: 3 } }))).toBeNull();
    expect(jobPrompt(job({ params: {} }))).toBeNull();
  });
});

describe('artefacts', () => {
  const done = job({ result: { artefacts: [model, image], metadata: {} } });

  it('are found by role', () => {
    expect(imageOf(done)).toBe(image);
    expect(modelOf(done)).toBe(model);
  });

  it('fall back to the media type when the role is unexpected', () => {
    const odd = job({ result: { artefacts: [{ ...image, role: 'picture' }], metadata: {} } });
    expect(imageOf(odd)?.path).toBe(image.path);
  });

  it('are absent before the job succeeded', () => {
    expect(imageOf(job({ state: 'running' }))).toBeUndefined();
  });

  it('give the board of views by its role only', () => {
    const board = { role: 'views', path: 'jobs/b/views.png', media_type: 'image/png', bytes: 30 };
    const input = { role: 'input', path: 'jobs/b/input.png', media_type: 'image/png', bytes: 5 };
    const withBoard = job({ result: { artefacts: [model, board, input], metadata: {} } });
    expect(viewsOf(withBoard)).toBe(board);
    // Another picture of a model job is not its board.
    expect(viewsOf(job({ result: { artefacts: [model, input], metadata: {} } }))).toBeUndefined();
  });
});

describe('referenceOf', () => {
  const picture = job({
    id: 'picture',
    params: { prompt: 'a vase' },
    result: { artefacts: [image], metadata: {} }
  });
  const shape = job({
    id: 'shape',
    task: 'shape.generate',
    params: { image: image.path },
    parent: 'picture'
  });
  const exported = job({
    id: 'export',
    task: 'shape.export',
    params: { latent: 'jobs/shape/latent.npz' },
    parent: 'shape'
  });
  const again = job({ ...exported, id: 'again', parent: 'export' });

  it('is the picture a generation names, with its prompt', () => {
    expect(referenceOf(shape, [picture, shape])).toEqual({ image: image.path, request: 'a vase' });
  });

  it('is found up the line for an export, and for an export of an export', () => {
    const all = [picture, shape, exported, again];
    expect(referenceOf(exported, all)?.image).toBe(image.path);
    expect(referenceOf(again, all)).toEqual({ image: image.path, request: 'a vase' });
  });

  it('has no request when the job of the picture is not loaded or has no prompt', () => {
    expect(referenceOf(shape, [shape])).toEqual({ image: image.path, request: null });
  });

  it('is unknown when the line is not loaded', () => {
    expect(referenceOf(exported, [exported])).toBeNull();
  });
});

describe('sourceJobOf', () => {
  it('finds the image job behind a 3D job', () => {
    const source = job({ id: 'a', result: { artefacts: [image], metadata: {} } });
    const shape = job({ id: 'b', task: 'shape.generate', params: { image: image.path } });
    expect(sourceJobOf(shape, [shape, source])).toBe(source);
  });
});

describe('modelUsedBy', () => {
  const descriptor = {
    id: 'flux',
    title: 'FLUX',
    licence: { name: 'Apache-2.0', commercial_use: 'allowed' as const },
    memory: { vram_mb: 1, ram_mb: 1 },
    parked_ram_mb: 1
  };
  const workers: WorkerInfo[] = [
    {
      name: 'image',
      reachable: true,
      manifest: {
        protocol: { major: 1, minor: 0 },
        name: 'image',
        simulated: false,
        tasks: [
          { name: 'image.generate', title: 'Image', lane: 'gpu', model: 'flux', params_schema: {} }
        ],
        models: [descriptor]
      }
    }
  ];

  it('follows the task to its model', () => {
    expect(modelUsedBy(job({}), workers)).toBe(descriptor);
  });

  it('gives nothing for an unknown worker', () => {
    expect(modelUsedBy(job({ worker: 'other' }), workers)).toBeUndefined();
  });
});

describe('jobFileName', () => {
  it('returns the trimmed name of an imported file', () => {
    expect(jobFileName(job({ params: { file_name: ' vase.png ' } }))).toBe('vase.png');
  });

  it('returns null when there is none', () => {
    expect(jobFileName(job({ params: { file_name: '  ' } }))).toBeNull();
    expect(jobFileName(job({ params: {} }))).toBeNull();
  });
});

describe('latentOf', () => {
  const latent = {
    role: 'latent',
    path: 'jobs/b/latent.json',
    media_type: 'application/json',
    bytes: 5
  };

  it('is the latent artefact a generation kept', () => {
    const generated = job({
      task: 'shape.generate',
      result: { artefacts: [model, latent], metadata: {} }
    });
    expect(latentOf(generated)).toBe(latent.path);
  });

  it('is the latent an export started from, whatever its own artefacts', () => {
    const exported = job({
      task: 'shape.export',
      params: { latent: latent.path, preset: 'game' },
      result: { artefacts: [model], metadata: {} }
    });
    expect(latentOf(exported)).toBe(latent.path);
  });

  it('is absent when the worker kept none', () => {
    const generated = job({ task: 'shape.generate', result: { artefacts: [model], metadata: {} } });
    expect(latentOf(generated)).toBeUndefined();
    expect(latentOf(job({ task: 'shape.export', params: {} }))).toBeUndefined();
  });
});
