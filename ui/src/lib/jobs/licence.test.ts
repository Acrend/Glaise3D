import { describe, expect, it } from 'vitest';
import type { CommercialUse, Job, ModelDescriptor, WorkerInfo } from '../api/types';
import { assemblySources, freerModels, lineLicence, lineModels, resultUse } from './licence';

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
] as const;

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

describe('lineLicence of a shape made with secondary models', () => {
  const trellis = model('trellis', 'conditional');
  const glaise = model('glaise', 'allowed');
  const nvdiffrast = { ...model('nvdiffrast', 'forbidden'), title: 'nvdiffrast' };
  const rmbg = { ...model('rmbg-2.0', 'forbidden'), title: 'RMBG-2.0' };

  function shapeWorker(task: string, primary = trellis): WorkerInfo {
    const shape = worker('shape', task, primary);
    shape.manifest?.models.push(glaise, nvdiffrast, rmbg);
    return shape;
  }

  it('names nvdiffrast on an export and the rig and clip made from it', () => {
    const exported = {
      ...job('exported', 'shape', 'shape.export'),
      params: { rasteriser: 'nvdiffrast' }
    };
    const rigged = job('rigged', 'rig', 'rig.generate', 'exported');
    const animated = job('animated', 'animation', 'animation.generate', 'rigged');
    const freeAnimation = worker('animation', 'animation.generate', model('free', 'allowed'));
    const chain = [exported, rigged, animated];
    const available = [shapeWorker('shape.export'), workers[1], freeAnimation];
    for (const result of chain) {
      expect(lineLicence(result, chain, available)).toEqual({
        from: exported,
        use: 'forbidden',
        model: nvdiffrast
      });
    }
    expect(lineLicence(animated, chain, [...workers, shapeWorker('shape.export')])?.model.id).toBe(
      'unimate'
    );
  });

  it('counts the cut-out tool and keeps the main model first on a tie', () => {
    const generated = {
      ...job('generated', 'shape', 'shape.generate'),
      params: { cutout: 'rmbg-2.0', rasteriser: 'glaise' }
    };
    expect(lineLicence(generated, [], [shapeWorker('shape.generate')])?.model).toBe(rmbg);
    const forbidden = model('forbidden-shape', 'forbidden');
    expect(lineLicence(generated, [], [shapeWorker('shape.generate', forbidden)])?.model).toBe(
      forbidden
    );
  });

  it('adds no restriction for the default rasteriser, implicit or explicit', () => {
    const exported = job('exported', 'shape', 'shape.export');
    const available = [shapeWorker('shape.export')];
    for (const params of [{}, { rasteriser: 'glaise' }]) {
      const current = { ...exported, params };
      expect(lineLicence(current, [], available)).toEqual({
        from: current,
        use: 'conditional',
        model: trellis
      });
    }
  });

  it('only considers secondary models from the worker that ran the job', () => {
    const generated = {
      ...job('generated', 'another-shape', 'shape.generate'),
      params: { cutout: 'rmbg-2.0', rasteriser: 'nvdiffrast' }
    };
    const another = worker('another-shape', 'shape.generate', trellis);
    expect(lineLicence(generated, [], [shapeWorker('shape.generate'), another])?.model).toBe(
      trellis
    );
  });
});

// An assembled character: its picture is its parent, its pieces come from two other creations
// (a picture of the piece, then its 3D model) and its block from a model of its own picture.
// No worker is declared for the assembly: it has no model, so its jobs add nothing by themselves.
function assembly(shapeUse: CommercialUse, pieceUse: CommercialUse = 'allowed') {
  const all = [
    worker('image', 'image.generate', model('flux', 'allowed')),
    worker('pieces', 'image.pieces', model('qwen', pieceUse)),
    worker('shape', 'shape.generate', model('trellis', shapeUse))
  ];
  const knight = job('knight', 'image', 'image.generate');
  const block = job('block', 'shape', 'shape.generate', 'knight');
  const helmetPicture = job('helmet', 'pieces', 'image.pieces');
  const helmetModel = job('helmet-3d', 'shape', 'shape.generate', 'helmet');
  const swordPicture = job('sword', 'pieces', 'image.pieces');
  const swordModel = job('sword-3d', 'shape', 'shape.generate', 'sword');
  const merged: Job = {
    ...job('merged', 'assembly', 'assembly.merge', 'knight'),
    params: {
      master: 'jobs/knight/image.png',
      block: 'jobs/block/model.glb',
      pieces: [
        { model: 'jobs/helmet-3d/model.glb', cutout: 'jobs/helmet-3d/cut_out.png', role: 'worn' },
        { model: 'jobs/sword-3d/model.glb', role: 'held' }
      ]
    }
  };
  const pieces = [helmetPicture, helmetModel, swordPicture, swordModel];
  return { all, knight, block, pieces, merged, helmetModel, helmetPicture, swordModel };
}

describe('assemblySources', () => {
  it('names each job an assembly reads a file of, once', () => {
    const { merged, knight } = assembly('allowed');
    expect(assemblySources(merged)).toEqual(['knight', 'block', 'helmet-3d', 'sword-3d']);
    expect(assemblySources(knight)).toEqual([]);
  });

  it('ignores parameters that are not paths of job files', () => {
    const odd = { ...job('odd', 'assembly', 'assembly.place'), params: { pieces: [3, null, {}] } };
    expect(assemblySources(odd)).toEqual([]);
    expect(assemblySources({ ...odd, params: { block: 'imports/a.glb', pieces: 'none' } })).toEqual(
      []
    );
  });
});

describe('lineLicence of an assembled character', () => {
  it('reads conditional and names the shape model that made the pieces', () => {
    const { all, knight, block, pieces, merged } = assembly('conditional');
    const answer = lineLicence(merged, [knight, block, ...pieces, merged], all);
    expect(answer?.use).toBe('conditional');
    expect(answer?.model.id).toBe('trellis');
  });

  it('reads forbidden when the picture of one piece was drawn by a forbidden model', () => {
    const { all, knight, block, pieces, merged, helmetPicture } = assembly('allowed', 'forbidden');
    const answer = lineLicence(merged, [knight, block, ...pieces, merged], all);
    expect(answer?.use).toBe('forbidden');
    expect(answer?.model.id).toBe('qwen');
    expect(answer?.from).toBe(helmetPicture);
  });

  it('counts the pieces under a rig made from the assembled model', () => {
    const { all, knight, block, pieces, merged } = assembly('conditional');
    const rigged = job('rigged', 'rig', 'rig.generate', 'merged');
    const rigWorker = worker('rig', 'rig.generate', model('skin', 'allowed'));
    const answer = lineLicence(
      rigged,
      [knight, block, ...pieces, merged, rigged],
      [...all, rigWorker]
    );
    expect(answer?.use).toBe('conditional');
    expect(answer?.model.id).toBe('trellis');
  });
});

describe('resultUse', () => {
  const none = new Set<string>();

  it('is the licence of the line, and sure, when every job is known', () => {
    const answer = resultUse(clip, line, workers, none);
    expect(answer.licence?.use).toBe('forbidden');
    expect(answer.unknown).toEqual([]);
    expect(answer.unsure).toBe(false);
  });

  it('asks for the jobs of the pieces, then for the pictures they were made from', () => {
    const { all, knight, block, merged, helmetModel, swordModel } = assembly('conditional');
    const first = resultUse(merged, [knight, block, merged], all, none);
    expect(first.unknown).toEqual(['helmet-3d', 'sword-3d']);
    const second = resultUse(merged, [knight, block, merged, helmetModel, swordModel], all, none);
    expect(second.unknown).toEqual(['helmet', 'sword']);
  });

  it('does not claim "allowed" while a piece is not known, and says so once it is lost', () => {
    const { all, knight, merged } = assembly('conditional');
    const loading = resultUse(merged, [knight, merged], all, none);
    expect(loading.licence).toBeNull();
    expect(loading.unsure).toBe(false);
    const lost = resultUse(merged, [knight, merged], all, new Set(['sword-3d']));
    expect(lost.licence).toBeNull();
    expect(lost.unsure).toBe(true);
  });

  it('keeps a restriction already found when a piece is lost', () => {
    const { all, knight, block, pieces, merged, swordModel } = assembly('conditional');
    const known = [knight, block, ...pieces, merged].filter((one) => one !== swordModel);
    const answer = resultUse(merged, known, all, new Set(['sword-3d']));
    expect(answer.licence?.use).toBe('conditional');
    expect(answer.unsure).toBe(true);
  });

  it('is sure of "forbidden" whatever is missing: nothing is stricter', () => {
    const { all, knight, pieces, merged, swordModel } = assembly('allowed', 'forbidden');
    const known = [knight, ...pieces, merged].filter((one) => one !== swordModel);
    const answer = resultUse(merged, known, all, new Set(['block', 'sword-3d']));
    expect(answer.licence?.use).toBe('forbidden');
    expect(answer.unsure).toBe(false);
  });
});

describe('lineModels', () => {
  it('lists every model of the line once, strictest first', () => {
    const titles = lineModels(clip, line, workers).map((one) => one.id);
    expect(titles).toEqual(['unimate', 'flux', 'skin']);
  });

  it('lists the tools a shape job names beside its model', () => {
    const trellis = model('trellis', 'conditional');
    const shape = worker('shape', 'shape.generate', trellis);
    shape.manifest?.models.push(model('rmbg-2.0', 'forbidden'), model('nvdiffrast', 'forbidden'));
    const shaped = {
      ...job('shaped', 'shape', 'shape.generate'),
      params: { cutout: 'rmbg-2.0', rasteriser: 'nvdiffrast' }
    };
    expect(lineModels(shaped, [shaped], [shape]).map((one) => one.id)).toEqual([
      'rmbg-2.0',
      'nvdiffrast',
      'trellis'
    ]);
  });

  it('keeps the nearest first among equally strict models, and counts a model used twice once', () => {
    const again = job('again', 'image', 'image.generate', 'clip');
    expect(lineModels(again, [...line, again], workers).map((one) => one.id)).toEqual([
      'unimate',
      'flux',
      'skin'
    ]);
  });
});

describe('freerModels', () => {
  function withRole(id: string, use: CommercialUse, role: string): ModelDescriptor {
    return { ...model(id, use), role };
  }
  const qwen = withRole('qwen', 'forbidden', 'image');
  const klein = withRole('klein', 'allowed', 'image');
  const flux3 = withRole('flux3', 'conditional', 'image');
  const trellis = withRole('trellis', 'conditional', 'shape');
  const images = worker('image', 'image.generate', qwen);
  images.manifest?.models.push(klein, flux3);
  const offered = [images, worker('shape', 'shape.generate', trellis)];

  it('names the models of the same role under a licence that allows more', () => {
    expect(freerModels(qwen, offered).map((one) => one.id)).toEqual(['klein', 'flux3']);
    expect(freerModels(flux3, offered).map((one) => one.id)).toEqual(['klein']);
  });

  it('is empty when nothing freer does the same work', () => {
    expect(freerModels(klein, offered)).toEqual([]);
    expect(freerModels(trellis, offered)).toEqual([]);
    expect(freerModels(model('plain', 'forbidden'), offered)).toEqual([]);
  });
});

describe('lineLicence of a repainted model', () => {
  it('is forbidden through UltraTex, for the repaint and for the rig made from it', () => {
    const shape = worker('shape', 'shape.generate', model('trellis', 'conditional'));
    shape.manifest?.tasks.push({
      name: 'shape.repaint',
      title: 'shape.repaint',
      lane: 'gpu',
      model: 'ultratex',
      params_schema: {}
    });
    shape.manifest?.models.push(model('ultratex', 'forbidden'));
    const generated = job('generated', 'shape', 'shape.generate');
    const repainted = job('repainted', 'shape', 'shape.repaint', 'generated');
    const rigged = job('rigged', 'rig', 'rig.generate', 'repainted');
    const chain = [generated, repainted, rigged];
    const available = [shape, workers[1]];
    expect(lineLicence(generated, chain, available)?.use).toBe('conditional');
    for (const result of [repainted, rigged]) {
      const answer = lineLicence(result, chain, available);
      expect(answer?.use).toBe('forbidden');
      expect(answer?.model.id).toBe('ultratex');
      expect(answer?.from).toBe(repainted);
    }
  });
});
