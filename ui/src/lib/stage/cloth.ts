// The clothes of a rigged character, as the Textile animation tab shows them. A garment is a
// chain the control plane runs alone: a picture drawn from the user's words, its 3D model, then
// the cloth cut to the rig and coloured from that model (`cloth.garment`). Each simulation drapes
// some garments on one clip (`cloth.simulate`). See ADR 0061.
import { garmentDesign, patternZones } from './pattern';
import type { Job, Step } from '../api/types';
import { artByRole, modelOf } from '../jobs/inspect';
import {
  ANIMATION_TASK,
  CLOTH_GARMENT_TASK,
  CLOTH_SIMULATE_TASK,
  CLOTH_TASKS,
  IMAGE_TASK,
  RIG_TASK,
  SHAPE_TASK
} from '../jobs/params';

export const GARMENT_SLOTS = ['upper', 'lower', 'head', 'back'] as const;
export type GarmentSlot = (typeof GARMENT_SLOTS)[number];

/** The models a garment is drawn with: the ones that fit an 8 GB card (ADR 0035). */
export const GARMENT_IMAGE_MODEL = 'flux-3-klein-int8';
export const GARMENT_SHAPE_MODEL = 'trellis-2-4b-int8';
export const GARMENT_RESOLUTION = 512;

/**
 * The settings of one garment as the form holds them: whole numbers, percentages for the
 * fractions the worker takes between 0 and 1.
 */
export interface GarmentSettings {
  pattern?: string;
  length: number;
  fullness: number;
  pleats: number;
  straps: boolean;
  easeMm: number;
  layer: number;
  roughness: number;
  sheen: number;
  stiffness: number;
  weight: number;
}

export const DEFAULT_SETTINGS: GarmentSettings = {
  length: 50,
  fullness: 50,
  pleats: 12,
  straps: true,
  easeMm: 5,
  layer: 0,
  roughness: 75,
  sheen: 40,
  stiffness: 50,
  weight: 50
};

/** The bounds of each slider, in the units the form shows. */
export const SETTING_RANGES = {
  length: { min: 0, max: 100, step: 5 },
  fullness: { min: 0, max: 100, step: 5 },
  pleats: { min: 0, max: 24, step: 1 },
  easeMm: { min: 0, max: 30, step: 1 },
  roughness: { min: 0, max: 100, step: 5 },
  sheen: { min: 0, max: 100, step: 5 },
  stiffness: { min: 0, max: 100, step: 5 },
  weight: { min: 0, max: 100, step: 5 }
} as const;
export type RangedSetting = keyof typeof SETTING_RANGES;
export const GARMENT_LAYERS = [0, 1, 2, 3] as const;

/** The settings each part of the body uses: a top has no flare, only a skirt has pleats. */
export function settingsOf(slot: GarmentSlot): RangedSetting[] {
  const shape: RangedSetting[] =
    slot === 'lower'
      ? ['length', 'fullness', 'pleats']
      : slot === 'upper'
        ? ['length']
        : ['length', 'fullness'];
  return [...shape, 'easeMm', 'roughness', 'sheen', 'stiffness', 'weight'];
}

const fraction = (percent: number) => Math.round(percent) / 100;
const percent = (value: unknown, fallback: number) =>
  typeof value === 'number' ? Math.round(value * 100) : fallback;
const whole = (value: unknown, fallback: number) => (typeof value === 'number' ? value : fallback);

/** The parameters of `cloth.garment` for these settings, without its two files. */
export function garmentParams(slot: GarmentSlot, settings: GarmentSettings) {
  return {
    slot,
    ...(settings.pattern ? { pattern: settings.pattern } : {}),
    length: fraction(settings.length),
    fullness: fraction(settings.fullness),
    pleats: Math.round(settings.pleats),
    straps: settings.straps,
    ease_mm: Math.round(settings.easeMm),
    layer: settings.layer,
    roughness: fraction(settings.roughness),
    sheen: fraction(settings.sheen),
    stiffness: fraction(settings.stiffness),
    weight: fraction(settings.weight)
  };
}

/** The settings a garment job was asked with, read back for the form that edits it. */
export function settingsFrom(params: Record<string, unknown>): GarmentSettings {
  const d = DEFAULT_SETTINGS;
  return {
    ...(typeof params.pattern === 'string' && params.pattern ? { pattern: params.pattern } : {}),
    length: percent(params.length, d.length),
    fullness: percent(params.fullness, d.fullness),
    pleats: whole(params.pleats, d.pleats),
    straps: typeof params.straps === 'boolean' ? params.straps : d.straps,
    easeMm: whole(params.ease_mm, d.easeMm),
    layer: whole(params.layer, d.layer),
    roughness: percent(params.roughness, d.roughness),
    sheen: percent(params.sheen, d.sheen),
    stiffness: percent(params.stiffness, d.stiffness),
    weight: percent(params.weight, d.weight)
  };
}

// The picture of a garment must show the garment alone, flat on white, for TRELLIS to model it
// and for its colours to be laid on the cloth. The user writes only what the garment is.
const PROMPT_HEAD = 'Product photo of one garment alone: ';
const PROMPT_TAIL =
  '. Front view, centred, the whole garment visible, plain white background, no person, no mannequin.';

export function garmentPrompt(words: string): string {
  return `${PROMPT_HEAD}${words.trim().replace(/[.\s]+$/, '')}${PROMPT_TAIL}`;
}

/** The words the user wrote, read back from the prompt of the picture of a garment. */
export function garmentWords(prompt: unknown): string {
  if (typeof prompt !== 'string') return '';
  if (prompt.startsWith(PROMPT_HEAD) && prompt.endsWith(PROMPT_TAIL))
    return prompt.slice(PROMPT_HEAD.length, -PROMPT_TAIL.length);
  return prompt;
}

/**
 * The request that makes one garment: a picture attached to the rig's creation, then its 3D
 * model, then the cloth. `rig` is the path of the rig artefact.
 */
export function garmentRequest(
  words: string,
  rig: string,
  slot: GarmentSlot,
  settings: GarmentSettings
): { task: string; params: Record<string, unknown>; then: Step[] } {
  return {
    task: IMAGE_TASK,
    params: { prompt: garmentPrompt(words), model: GARMENT_IMAGE_MODEL },
    then: [
      {
        task: SHAPE_TASK,
        params: { resolution: GARMENT_RESOLUTION, preset: 'game', model: GARMENT_SHAPE_MODEL },
        param: 'image',
        role: 'image',
        then: [
          {
            task: CLOTH_GARMENT_TASK,
            params: { rig, ...garmentParams(slot, settings) },
            param: 'look',
            role: 'model'
          }
        ]
      }
    ]
  };
}

/** The parameters of a `cloth.garment` job, or of the step of a chain that will create one. */
function garmentStep(job: Job): Record<string, unknown> | undefined {
  if (job.task === CLOTH_GARMENT_TASK) return job.params as Record<string, unknown>;
  const search = (steps: readonly Step[]): Record<string, unknown> | undefined => {
    for (const step of steps) {
      if (step.task === CLOTH_GARMENT_TASK) return step.params;
      const found = search(step.then ?? []);
      if (found) return found;
    }
  };
  return search(job.then ?? []);
}

const isSlot = (value: unknown): value is GarmentSlot =>
  GARMENT_SLOTS.includes(value as GarmentSlot);

/** One garment of a rig: the picture it started from, and what was made from it since. */
export interface Garment {
  /** The picture drawn from the user's words: the garment's identity. */
  root: Job;
  slot: GarmentSlot;
  words: string;
  /** The 3D model of the garment, once there is one: new cuts start from it. */
  look?: Job;
  /** Every cut of the garment, newest first. */
  cuts: Job[];
  /** The cut that is used: the newest that succeeded, else the newest. */
  current?: Job;
  /** The job that tells how the garment is doing: its newest cut, or the step it is at. */
  latest: Job;
  settings: GarmentSettings;
}

const newest = (a: Job, b: Job) => b.created_at - a.created_at || b.id.localeCompare(a.id);

function childrenOf(jobs: readonly Job[]) {
  const children = new Map<string, Job[]>();
  for (const job of jobs) {
    if (!job.parent) continue;
    children.set(job.parent, [...(children.get(job.parent) ?? []), job]);
  }
  return children;
}

/**
 * The jobs of a creation that dress a character: everything made from a rig or a clip that is not
 * a rig or a clip itself. The other tabs leave them out.
 */
export function clothJobIds(line: readonly Job[]): Set<string> {
  const children = childrenOf(line);
  const found = new Set<string>();
  const visit = (job: Job) => {
    for (const child of children.get(job.id) ?? []) {
      if (child.task === RIG_TASK || child.task === ANIMATION_TASK || found.has(child.id)) continue;
      found.add(child.id);
      visit(child);
    }
  };
  for (const job of line) {
    if (CLOTH_TASKS.includes(job.task)) found.add(job.id);
    if (job.task === RIG_TASK || job.task === ANIMATION_TASK) visit(job);
  }
  return found;
}

/** The garments made for `rig`, oldest first, so that new ones join the end of their list. */
export function garmentsOf(rig: Job, line: readonly Job[]): Garment[] {
  const children = childrenOf(line);
  const below = (job: Job): Job[] =>
    (children.get(job.id) ?? []).flatMap((child) => [child, ...below(child)]);
  const garments: Garment[] = [];
  for (const root of (children.get(rig.id) ?? []).filter((job) => job.task === IMAGE_TASK)) {
    const step = garmentStep(root);
    if (!step || !isSlot(step.slot)) continue;
    const made = below(root).sort(newest);
    const look = made.find((job) => job.task === SHAPE_TASK && job.state === 'succeeded');
    const cuts = made.filter((job) => job.task === CLOTH_GARMENT_TASK);
    const current = cuts.find((job) => job.state === 'succeeded') ?? cuts[0];
    const latest = cuts[0] ?? made[0] ?? root;
    const params = (cuts[0] ? cuts[0].params : step) as Record<string, unknown>;
    const settings = settingsFrom(params);
    garments.push({
      root,
      slot: patternZones(step.slot, garmentDesign(step.slot, settings.pattern))[0] ?? step.slot,
      words: garmentWords((root.params as { prompt?: unknown }).prompt),
      look,
      cuts,
      current,
      latest,
      settings
    });
  }
  return garments.sort((a, b) => -newest(a.root, b.root));
}

/** The garment file of a cut that succeeded: what a simulation is given. */
export const garmentFileOf = (job: Job | undefined) =>
  job?.state === 'succeeded' ? artByRole(job, 'garment')?.path : undefined;

/** The 3D model of the look a new cut starts from. */
export const lookOf = (garment: Garment) => garment.look && modelOf(garment.look)?.path;

/** The simulations of the clips of a rig, newest first. */
export function simulationsOf(clips: readonly Job[], line: readonly Job[], rigId: string): Job[] {
  const ids = new Set(clips.map((clip) => clip.id));
  return line
    .filter(
      (job) =>
        job.task === CLOTH_SIMULATE_TASK &&
        !!job.parent &&
        (job.params.rest_preview ? job.parent === rigId : ids.has(job.parent))
    )
    .sort(newest);
}

/** The parameters of `cloth.simulate`: a clip and the garment files to drape on it. */
export function simulateParams(animation: string, garments: readonly string[]) {
  return { animation, garments: [...garments] };
}

/** Which of the three steps a garment is at: its picture, its 3D model, or its cut. */
export function stepOf(job: Job): 'picture' | 'model' | 'cut' {
  return job.task === CLOTH_GARMENT_TASK ? 'cut' : job.task === SHAPE_TASK ? 'model' : 'picture';
}

export const MAX_GARMENTS = 12;

export const fabrics = {
  cotton: { roughness: 75, sheen: 30, stiffness: 40, weight: 40 },
  silk: { roughness: 20, sheen: 80, stiffness: 10, weight: 15 },
  denim: { roughness: 85, sheen: 15, stiffness: 85, weight: 80 },
  wool: { roughness: 95, sheen: 45, stiffness: 60, weight: 75 }
} as const;
export type Fabric = keyof typeof fabrics;
export const fabricNames = Object.keys(fabrics) as Fabric[];
export function fabricOf(settings: GarmentSettings) {
  return fabricNames.find((name) => {
    const fabric = fabrics[name];
    return (Object.keys(fabric) as (keyof typeof fabric)[]).every(
      (key) => settings[key] === fabric[key]
    );
  });
}
