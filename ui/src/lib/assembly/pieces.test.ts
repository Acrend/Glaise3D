import { describe, expect, it } from 'vitest';
import type { Job } from '../api/types';
import { restoreDraft, snapshotDraft } from './draft';
import { mergeParams, placedParts, placementParams, readyPieces, type ReadyPiece } from './pieces';
import { IDENTITY_TRANSFORM } from './transforms';

const master: Job = {
  id: 'master',
  creation: 'master',
  worker: 'image',
  state: 'succeeded',
  created_at: 1,
  task: 'image.generate',
  params: {}
};
const arm: ReadyPiece = {
  picture: { ...master, id: 'arm', creation: 'arm', task: 'image.piece' },
  role: 'arm',
  designation: '',
  model: 'arm.glb',
  cutout: 'cutout.png'
};
const hair: ReadyPiece = {
  ...arm,
  role: 'hair',
  picture: { ...arm.picture, id: 'hair' },
  model: 'hair.glb',
  key: 'bright green'
};
const inputs = [arm, hair];
const reply = {
  pieces: [
    { ...IDENTITY_TRANSFORM, id: 'arm', position: [0.22, 0, 0] },
    { ...IDENTITY_TRANSFORM, id: 'arm', position: [-0.22, 0, 0], mirror: true },
    { ...IDENTITY_TRANSFORM, id: 'hair' }
  ]
};

describe('assembly requests and drafts', () => {
  it('passes the shape file and cutout for the master, plus the key of a hair piece', () => {
    const shape: Job = {
      ...master,
      id: 'block',
      parent: master.id,
      task: 'shape.generate',
      result: {
        metadata: {},
        artefacts: [
          { path: 'block.glb', role: 'model', bytes: 5, media_type: 'model/gltf-binary' },
          { path: 'master-cutout.png', role: 'cut_out', bytes: 5, media_type: 'image/png' }
        ]
      }
    };
    const picture: Job = {
      ...master,
      result: {
        metadata: {},
        artefacts: [{ path: 'master.png', role: 'image', bytes: 5, media_type: 'image/png' }]
      }
    };
    const exported: Job = {
      ...shape,
      id: 'later',
      created_at: 4,
      parent: shape.id,
      task: 'shape.export',
      result: {
        metadata: {},
        artefacts: [
          { path: 'latest.glb', role: 'model', bytes: 5, media_type: 'model/gltf-binary' }
        ]
      }
    };
    expect(
      placementParams('master.png', picture, [shape, picture, exported], inputs)
    ).toMatchObject({
      master: 'master.png',
      master_cutout: 'master-cutout.png',
      block: 'latest.glb',
      pieces: [
        { id: 'arm', role: 'arm', model: 'arm.glb', cutout: 'cutout.png' },
        { id: 'hair', role: 'hair', model: 'hair.glb', key: 'bright green' }
      ]
    });
  });

  it('preserves both copies of a mirrored part and submits the edited row-major matrix', () => {
    const parts = placedParts(reply, inputs);
    expect(parts.map((part) => part.id)).toEqual(['arm:0', 'arm:1', 'hair:0']);
    const params = mergeParams('master.png', parts, 2048);
    expect(params.pieces[1]?.matrix).toEqual([-1, 0, 0, -0.22, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
    expect(params.pieces[2]?.key).toBe('bright green');
    expect(placedParts({ pieces: [reply.pieces[0]] }, inputs)).toEqual([]);
  });

  it('restores edited transforms and removed parts only when the model inputs match', () => {
    const parts = placedParts(reply, inputs);
    const edited = parts
      .filter((part) => part.id !== 'arm:0')
      .map((part) => ({
        ...part,
        transform: { ...part.transform, scale: 2 }
      }));
    const saved = snapshotDraft(parts, { parts: edited, atlas: 1024 });
    expect(restoreDraft(parts, saved)).toEqual({ parts: edited, atlas: 1024 });
    const changed = parts.map((part) => ({ ...part, model: 'different.glb' }));
    expect(restoreDraft(changed, saved)).toEqual({ parts: changed, atlas: 4096 });
  });

  it('uses a finished redo for placement and keeps the existing model while its redo runs', () => {
    const redo = { ...arm, picture: { ...arm.picture, id: 'redo', created_at: 2 } };
    expect(readyPieces([arm, { ...redo, model: undefined }])).toEqual([arm]);
    expect(readyPieces([arm, redo])).toEqual([redo]);
  });
});
