import { describe, expect, it } from 'vitest';
import type { CommercialUse, Job, ModelDescriptor, WorkerInfo } from '../api/types';
import { lineLicence } from './licence';

function job(id: string, worker: string, task: string, parent?: string): Job {
  return { id, task, params: {}, state: 'succeeded', worker, created_at: 1, creation: 'p', parent };
}

function model(id: string, use: CommercialUse): ModelDescriptor {
  return {
    id,
    title: id.toUpperCase(),
    licence: { name: `${id} licence`, commercial_use: use },
    memory: { vram_mb: 1, ram_mb: 1 },
    parked_ram_mb: 1
  };
}

// One worker per task, as in the demo: picture (conditional), rig (free), animation (forbidden).
function worker(name: string, task: string, used: ModelDescriptor): WorkerInfo {
  return {
    name,
    reachable: true,
    manifest: {
      protocol: { major: 1, minor: 1 },
      name,
      simulated: true,
      tasks: [{ name: task, title: task, lane: 'gpu', model: used.id, params_schema: {} }],
      models: [used]
    }
  };
}

const workers = [
  worker('image', 'image.generate', model('flux', 'conditional')),
  worker('rig', 'rig.generate', model('skin', 'allowed')),
  worker('animation', 'animation.generate', model('unimate', 'forbidden'))
];

const picture = job('picture', 'image', 'image.generate');
const rig = job('rig', 'rig', 'rig.generate', 'picture');
const clip = job('clip', 'animation', 'animation.generate', 'rig');
const line = [picture, rig, clip];

describe('lineLicence', () => {
  it('is that of its own model for a job at the top of its line', () => {
    const answer = lineLicence(picture, line, workers);
    expect(answer?.use).toBe('conditional');
    expect(answer?.from).toBe(picture);
  });

  it('keeps the restriction of the picture under a free rig', () => {
    const answer = lineLicence(rig, line, workers);
    expect(answer?.use).toBe('conditional');
    expect(answer?.model.id).toBe('flux');
    expect(answer?.from).toBe(picture);
  });

  it('is forbidden for a clip, whatever is under it', () => {
    const answer = lineLicence(clip, line, workers);
    expect(answer?.use).toBe('forbidden');
    expect(answer?.model.id).toBe('unimate');
    expect(answer?.from).toBe(clip);
  });

  it('names the model of an ancestor when it is the strictest', () => {
    const answer = lineLicence(job('again', 'rig', 'rig.generate', 'clip'), [...line], workers);
    expect(answer?.use).toBe('forbidden');
    expect(answer?.from).toBe(clip);
  });

  it('names the nearest job when two models are equally strict', () => {
    const second = [...workers, worker('image2', 'image.generate', model('other', 'conditional'))];
    const near = job('near', 'image2', 'image.generate', 'picture');
    expect(lineLicence(near, [picture, near], second)?.from).toBe(near);
  });

  it('adds no restriction for a job whose model is unknown', () => {
    const imported = job('imported', 'import', 'image.import');
    const free = job('rig2', 'rig', 'rig.generate', 'imported');
    const answer = lineLicence(free, [imported, free], workers);
    expect(answer?.use).toBe('allowed');
    expect(answer?.from).toBe(free);
  });

  it('is unknown when no model of the line is known', () => {
    const imported = job('imported', 'import', 'image.import');
    expect(lineLicence(imported, [imported], workers)).toBeNull();
  });

  it('skips an ancestor that is not loaded and does not loop on bad data', () => {
    expect(lineLicence(rig, [rig], workers)?.use).toBe('allowed');
    const a = job('a', 'rig', 'rig.generate', 'b');
    const b = job('b', 'rig', 'rig.generate', 'a');
    expect(lineLicence(a, [a, b], workers)?.use).toBe('allowed');
  });
});
