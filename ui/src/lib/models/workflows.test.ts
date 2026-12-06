import { describe, expect, it } from 'vitest';
import type { CommercialUse, ModelDescriptor, TaskDescriptor, WorkerInfo } from '../api/types';
import { catalogue, leftToDownloadMb, resolveWorkflows } from './workflows';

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

function worker(
  name: string,
  models: ModelDescriptor[],
  tasks = [name + '.generate'],
  extra: Partial<TaskDescriptor> = {}
): WorkerInfo {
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
        starts_creation: false,
        ...extra
      }))
    }
  };
}

describe('resolveWorkflows', () => {
  it('requires every task of a workflow, including the model-free assembly worker', () => {
    const image = worker('image', [model('image')]);
    const shape = worker('shape', [model('shape')]);
    expect(resolveWorkflows([image])).toEqual([]);
    const ids = (workers: WorkerInfo[]) => resolveWorkflows(workers).map(({ id }) => id);
    expect(ids([image, shape, { name: 'assembly', reachable: false }])).toEqual([
      'default',
      'open'
    ]);
    const pieces = worker('image', [model('image')], ['image.generate', 'image.piece']);
    const assembly = worker('assembly', [], ['assembly.merge']);
    expect(ids([pieces, shape, assembly])).toEqual(['default', 'open', 'pieces']);
  });

  it('shows a workflow naming a model only when that model is declared', () => {
    const shape = worker(
      'shape',
      [model('trellis'), { ...model('trellis-int8'), variant: 'int8' }, model('pixal3d')],
      ['shape.generate'],
      { model: 'trellis', models: ['trellis', 'trellis-int8', 'pixal3d'] }
    );
    const image = worker(
      'image',
      [
        model('klein'),
        { ...model('klein-nf4'), variant: 'NF4' },
        { ...model('klein3-int8'), variant: 'INT8' }
      ],
      ['image.generate'],
      { model: 'klein', models: ['klein', 'klein-nf4', 'klein3-int8'] }
    );
    const find = (workers: WorkerInfo[], id: string) =>
      resolveWorkflows(workers).find((workflow) => workflow.id === id);
    expect(find([image, shape], 'aligned')?.selected).toEqual({ shape: 'pixal3d', image: 'klein' });
    expect(find([image, shape], 'light')?.selected).toEqual({
      image: 'klein3-int8',
      shape: 'trellis-int8'
    });
    expect(find([worker('image', [model('klein')]), shape], 'light')).toBeUndefined();
    expect(find([image, worker('shape', [model('trellis')])], 'light')).toBeUndefined();
    expect(find([image, worker('shape', [model('trellis')])], 'aligned')).toBeUndefined();
    expect(find([image, shape], 'default')?.selected).toEqual({ image: 'klein', shape: 'trellis' });
  });

  it('keeps commercial models in the open chain when a role has one', () => {
    const shape = worker('shape', [model('a', 'forbidden'), model('b')], ['shape.generate'], {
      model: 'a',
      models: ['a', 'b']
    });
    const open = resolveWorkflows([worker('image', [model('image')]), shape]).find(
      ({ id }) => id === 'open'
    );
    expect(open?.selected.shape).toBe('b');
    expect(open?.licence.level).toBe('allowed');
  });

  it('selects both secondary roles without adding the built-in rasteriser to downloads', () => {
    const shape = worker(
      'shape',
      [
        model('trellis'),
        model('birefnet'),
        model('isnet'),
        { ...model('glaise'), download_mb: undefined },
        { ...model('nvdiffrast', 'forbidden'), download_mb: undefined }
      ],
      ['shape.generate'],
      {
        params_schema: {
          properties: {
            cutout: { enum: ['birefnet', 'isnet'], default: 'birefnet' },
            rasteriser: { enum: ['glaise', 'nvdiffrast'], default: 'glaise' }
          }
        }
      }
    );
    const workflows = resolveWorkflows([worker('image', [model('image')]), shape]);
    const defaultWorkflow = workflows.find(({ id }) => id === 'default');
    const open = workflows.find(({ id }) => id === 'open');
    expect(defaultWorkflow?.selected).toMatchObject({ cutout: 'birefnet', rasteriser: 'glaise' });
    expect(open?.selected).toMatchObject({ cutout: 'isnet', rasteriser: 'glaise' });
    expect(open?.models.find(({ model }) => model.id === 'glaise')?.hasFiles).toBe(false);
    expect(open?.needed.some(({ model }) => model.id === 'glaise')).toBe(false);
    expect(open?.licence.level).toBe('allowed');
  });

  it('counts the files of the models a workflow names, not unrelated ones', () => {
    const image = worker('image', [model('image'), model('helper')], ['image.generate']);
    image.status = {
      name: image.name,
      busy: false,
      model: { placement: 'none' },
      files: [
        { model: 'image', state: 'complete', disk_mb: 110 },
        { model: 'helper', state: 'partial', disk_mb: 30 }
      ]
    };
    const [workflow] = resolveWorkflows([worker('shape', [model('shape')]), image]);
    expect(workflow?.models.map(({ model, state }) => [model.id, state])).toEqual([
      ['image', 'complete'],
      ['shape', 'unknown']
    ]);
    expect(workflow?.installed).toBe(1);
  });

  it('uses the worst commercial licence and names all models at that level', () => {
    const rig = worker('rig', [model('rig', 'conditional')]);
    const animation = worker('animation', [model('clip', 'forbidden')]);
    expect(resolveWorkflows([rig, animation]).find(({ id }) => id === 'rig')?.licence).toEqual({
      level: 'forbidden',
      causes: ['clip']
    });
    const judge = worker('local-review', [model('judge', 'conditional')], ['image.review']);
    expect(catalogue([judge])[0]?.role).toBe('judge');
    expect(resolveWorkflows([judge])[0]?.licence).toEqual({
      level: 'conditional',
      causes: ['judge']
    });
  });

  it('distinguishes an active fetch and leaves a download estimate unknown when necessary', () => {
    const judge = worker('judge', [model('judge')], ['image.review']);
    judge.status = {
      name: judge.name,
      busy: true,
      model: { placement: 'none' },
      files: [{ model: 'judge', state: 'missing', disk_mb: 0 }],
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
  });
});

describe('leftToDownloadMb', () => {
  it('is the whole declared size when nothing is on disk', () => {
    expect(leftToDownloadMb({ download_mb: 31800 }, { state: 'missing', disk_mb: 0 })).toBe(31800);
    expect(leftToDownloadMb({ download_mb: 31800 }, undefined)).toBe(31800);
  });

  it('leaves out the files a variant already shares with its installed base', () => {
    // FLUX 3 Klein NVFP4: 26.1 GiB of encoder, VAE and prompt upsampler are those of BF16.
    expect(leftToDownloadMb({ download_mb: 31800 }, { state: 'partial', disk_mb: 26764 })).toBe(
      5036
    );
  });

  it('is nothing for a complete model', () => {
    expect(leftToDownloadMb({ download_mb: 100 }, { state: 'complete', disk_mb: 100 })).toBe(0);
  });

  it('cannot be told without a declared size, or when the cache is already larger', () => {
    expect(leftToDownloadMb({ download_mb: null }, { state: 'missing', disk_mb: 0 })).toBe(
      undefined
    );
    expect(leftToDownloadMb({ download_mb: 100 }, { state: 'partial', disk_mb: 120 })).toBe(
      undefined
    );
  });
});
