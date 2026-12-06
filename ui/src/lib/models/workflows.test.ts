import { describe, expect, it } from 'vitest';
import type { CommercialUse, ModelDescriptor, WorkerInfo } from '../api/types';
import { catalogue, resolveWorkflows } from './workflows';

function model(id: string, commercial_use: CommercialUse = 'allowed'): ModelDescriptor {
  return {
    id,
    title: id,
    licence: { name: id, commercial_use },
    memory: { ram_mb: 0, vram_mb: 0 },
    parked_ram_mb: 0,
    download_mb: 100
  };
}

function worker(name: string, models: ModelDescriptor[], tasks = [name + '.generate']): WorkerInfo {
  return {
    name,
    reachable: true,
    manifest: {
      name,
      simulated: false,
      protocol: { major: 1, minor: 0 },
      models,
      tasks: tasks.map((name) => ({
        name,
        title: name,
        lane: 'gpu',
        model: models[0]?.id,
        params_schema: {},
        starts_creation: false
      }))
    }
  };
}

describe('resolveWorkflows', () => {
  it('requires every manifest, including the model-free assembly worker', () => {
    const image = worker('image', [model('image')]);
    const shape = worker('shape', [model('shape')]);
    expect(resolveWorkflows([image])).toEqual([]);
    expect(
      resolveWorkflows([image, shape, { name: 'assembly', reachable: false }]).map(({ id }) => id)
    ).toEqual(['default']);
    const workflows = resolveWorkflows([image, shape, worker('assembly', [])]);
    expect(workflows.map(({ id }) => id)).toEqual(['default', 'pieces']);
    expect(workflows[1]?.models.map(({ model }) => model.id)).toEqual(['image', 'shape']);
  });

  it('includes auxiliary models and ignores file records without a manifest model', () => {
    const image = worker(
      'image',
      [model('image'), model('helper')],
      ['image.generate', 'image.edit']
    );
    image.status = {
      name: image.name,
      busy: false,
      model: { placement: 'none' },
      files: [
        { model: 'image', state: 'complete', disk_mb: 110 },
        { model: 'helper', state: 'partial', disk_mb: 30 },
        { model: 'unlisted', state: 'complete', disk_mb: 100 }
      ]
    };
    const [workflow] = resolveWorkflows([worker('shape', [model('shape')]), image]);
    expect(workflow?.models.map(({ model, state }) => [model.id, state])).toEqual([
      ['image', 'complete'],
      ['helper', 'partial'],
      ['shape', 'unknown']
    ]);
    expect(workflow?.installed).toBe(1);
    expect(workflow?.needed.map(({ model }) => model.id)).toEqual(['helper']);
    expect(workflow?.remaining).toBe(70);
  });

  it('uses the worst commercial licence and names all models at that level', () => {
    const rig = worker('rig', [model('rig', 'conditional')]);
    const animation = worker('animation', [
      model('clip', 'forbidden'),
      model('helper', 'forbidden')
    ]);
    expect(resolveWorkflows([rig, animation])[0]?.licence).toEqual({
      level: 'forbidden',
      causes: ['clip', 'helper']
    });
    const judge = worker(
      'local-review',
      [model('judge', 'conditional')],
      ['image.review', 'model.review']
    );
    expect(catalogue([judge])[0]?.kind).toBe('judge');
    expect(resolveWorkflows([judge])[0]?.licence).toEqual({
      level: 'conditional',
      causes: ['judge']
    });
  });

  it('distinguishes an active fetch and leaves a download estimate unknown when necessary', () => {
    const judge = worker('judge', [model('judge'), { ...model('helper'), download_mb: null }]);
    judge.status = {
      name: judge.name,
      busy: true,
      model: { placement: 'none' },
      files: ['judge', 'helper'].map((model) => ({ model, state: 'missing', disk_mb: 0 })),
      job: {
        id: 'fetch',
        model: 'judge',
        kind: 'fetch',
        state: 'running',
        progress: { stage: 'download', label: 'Downloading', step: 1, total: 2, fraction: 0.4 },
        started_at: 1
      }
    };
    const [workflow] = resolveWorkflows([judge]);
    expect(workflow?.models[0]?.state).toBe('running');
    expect(workflow?.models[0]?.fetch?.progress.fraction).toBe(0.4);
    expect(workflow?.needed.map(({ model }) => model.id)).toEqual(['helper']);
    expect(workflow?.remaining).toBeUndefined();
  });
});
