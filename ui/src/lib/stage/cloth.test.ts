import { describe, expect, it } from 'vitest';
import type { Job } from '../api/types';
import {
  ANIMATION_TASK,
  CLOTH_GARMENT_TASK,
  CLOTH_NEDO_TASK,
  CLOTH_SIMULATE_TASK,
  IMAGE_TASK,
  RIG_TASK,
  SHAPE_TASK
} from '../jobs/params';
import {
  DEFAULT_SETTINGS,
  fabricNames,
  fabrics,
  fabricOf,
  clothJobIds,
  garmentParams,
  garmentPrompt,
  garmentRequest,
  garmentWords,
  garmentsOf,
  settingsFrom,
  settingsOf
} from './cloth';
import { stageLine, tabOf } from './line';

function job(id: string, task: string, parent?: Job, role?: string, extra: Partial<Job> = {}): Job {
  return {
    id,
    task,
    worker: 'demo',
    params: {},
    parent: parent?.id,
    creation: parent?.creation ?? id,
    created_at: Number(id),
    state: 'succeeded',
    result: {
      metadata: {},
      artefacts: role
        ? [{ role, media_type: 'model/gltf-binary', path: `jobs/${id}/${role}`, bytes: 42 }]
        : []
    },
    ...extra
  };
}

const picture = job('1', IMAGE_TASK, undefined, 'image');
const model = job('2', SHAPE_TASK, picture, 'model');
const rig = job('3', RIG_TASK, model, 'rig');
const clip = job('4', ANIMATION_TASK, rig, 'animation');
const request = garmentRequest('a pleated skirt', 'jobs/3/rig', 'lower', DEFAULT_SETTINGS);
const garmentPicture = job('5', IMAGE_TASK, rig, 'image', {
  params: request.params,
  then: request.then
});
const garmentModel = job('6', SHAPE_TASK, garmentPicture, 'model');
const firstCut = job('7', CLOTH_GARMENT_TASK, garmentModel, 'garment', {
  params: { look: 'jobs/6/model', rig: 'jobs/3/rig', ...garmentParams('lower', DEFAULT_SETTINGS) }
});
const secondCut = job('8', CLOTH_GARMENT_TASK, garmentModel, undefined, {
  state: 'running',
  params: { ...firstCut.params, roughness: 0.2 }
});
const simulation = job('9', CLOTH_SIMULATE_TASK, clip, 'animation', {
  params: { animation: 'jobs/4/animation', garments: ['jobs/7/garment'] }
});
const all = [
  picture,
  model,
  rig,
  clip,
  garmentPicture,
  garmentModel,
  firstCut,
  secondCut,
  simulation
];

describe('garments of a rig', () => {
  it('asks for the picture alone on white and reads the words back', () => {
    const prompt = garmentPrompt('  a red scarf. ');
    expect(prompt).toContain('a red scarf. Front view');
    expect(garmentWords(prompt)).toBe('a red scarf');
    expect(garmentWords('free text')).toBe('free text');
  });

  it('chains the picture, its 3D model and the cut', () => {
    expect(request.params.model).toBe('flux-3-klein-int8');
    const shape = request.then[0]!;
    expect(shape).toMatchObject({ task: SHAPE_TASK, param: 'image', role: 'image' });
    expect(shape.params).toMatchObject({ resolution: 512, model: 'trellis-2-4b-int8' });
    expect(shape.then?.[0]).toMatchObject({
      task: CLOTH_GARMENT_TASK,
      param: 'look',
      role: 'model',
      params: { rig: 'jobs/3/rig', slot: 'lower', roughness: 0.75, ease_mm: 5 }
    });
  });

  it('round-trips the settings through the parameters of a cut', () => {
    const settings = { ...DEFAULT_SETTINGS, roughness: 35, easeMm: 12, straps: false };
    expect(settingsFrom(garmentParams('upper', settings))).toEqual(settings);
    expect(settingsOf('upper')).not.toContain('fullness');
    expect(settingsOf('lower')).toContain('pleats');
    expect(settingsOf('head')).not.toContain('pleats');
  });

  it('groups a garment, uses its newest cut that succeeded and shows the newest at work', () => {
    const garment = garmentsOf(rig, all)[0]!;
    expect(garment.slot).toBe('lower');
    expect(garment.words).toBe('a pleated skirt');
    expect(garment.look).toBe(garmentModel);
    expect(garment.current).toBe(firstCut);
    expect(garment.latest).toBe(secondCut);
    expect(garment.settings.roughness).toBe(20);
  });

  it('knows a garment by its chain before its cut exists', () => {
    const waiting = { ...garmentPicture, state: 'running' as const, result: undefined };
    const [garment] = garmentsOf(rig, [picture, model, rig, waiting]);
    expect(garment).toMatchObject({ slot: 'lower', latest: waiting, current: undefined });
  });
});

describe('the textile tab', () => {
  it('keeps the dressing out of the other tabs', () => {
    const ids = clothJobIds(all);
    expect([...ids].sort()).toEqual(['5', '6', '7', '8', '9']);
    const line = stageLine(firstCut, all);
    expect(line.picture).toBe(picture);
    expect(line.model).toBe(model);
    expect(line.models).toEqual([model]);
    expect(line.variants).toEqual([model]);
    expect(line.clips).toEqual([clip]);
    expect(line.simulations).toEqual([simulation]);
  });

  it('opens the library on the rig, even if a simulation exists', () => {
    expect(tabOf(firstCut)).toBe('cloth');
    expect(tabOf(simulation)).toBe('cloth');
    expect(tabOf(garmentPicture)).toBe('image');
    expect(stageLine(firstCut, all).jobForTab('cloth')).toBe(rig);
    expect(stageLine(picture, all).jobForTab('cloth')).toBe(rig);
    expect(stageLine(picture, [picture, model, rig, clip]).jobForTab('cloth')).toBe(rig);
    expect(stageLine(picture, [picture, model]).jobForTab('cloth')).toBeUndefined();
  });
});

it('keeps breeze tests with their rig even when there are no clips', () => {
  const wind = job('10', CLOTH_NEDO_TASK, rig, 'animation', { params: { rest_preview: true } });
  const other = job('11', CLOTH_SIMULATE_TASK, model, 'animation', {
    params: { rest_preview: true }
  });
  const line = stageLine(wind, [picture, model, rig, wind, other]);
  expect(line.simulations).toEqual([wind]);
  expect(line.clips).toEqual([]);
  expect(line.rig).toBe(rig);
});
it('round trips fabric presets without changing the cut', () => {
  for (const name of fabricNames) {
    const settings = { ...DEFAULT_SETTINGS, length: 75, layer: 2, ...fabrics[name] };
    expect(settingsFrom(garmentParams('upper', settings))).toEqual(settings);
    expect(fabricOf(settings)).toBe(name);
    expect(fabricOf({ ...settings, weight: 1 })).toBeUndefined();
  }
});
