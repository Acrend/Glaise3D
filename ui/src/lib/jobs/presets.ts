// Presets: named settings the user picks with one click, and the ones he saves himself.
// Everything here is pure; `state/presets.svelte.ts` keeps the saved ones in the browser.
import { RESOLUTIONS, type Preset, type Resolution } from './params';
import { presetFaces, presetTextureSize, type ModelOptions } from './model-settings';
import { postProcessKey, postProcessKeyOf, withPostProcessKey } from './post-process';

/** A preset the user saved: a name and what it sets (a prompt text, or the settings of a model). */
export interface OwnPreset<T> {
  id: string;
  name: string;
  value: T;
}

const MAX_NAME_LENGTH = 40;

export function cleanName(raw: string): string {
  return raw.trim().replace(/\s+/g, ' ').slice(0, MAX_NAME_LENGTH);
}

/** Two presets with the same name could not be told apart on their buttons: number the newcomer. */
export function uniqueName<T>(list: readonly OwnPreset<T>[], name: string, exceptId?: string) {
  const taken = new Set(list.filter((item) => item.id !== exceptId).map((item) => item.name));
  let candidate = name;
  for (let n = 2; taken.has(candidate); n++) candidate = `${name} ${n}`;
  return candidate;
}

export function addPreset<T>(
  list: readonly OwnPreset<T>[],
  rawName: string,
  value: T,
  id: string
): OwnPreset<T>[] {
  const name = cleanName(rawName);
  return name ? [...list, { id, name: uniqueName(list, name), value }] : [...list];
}

export function renamePreset<T>(list: readonly OwnPreset<T>[], id: string, rawName: string) {
  const name = cleanName(rawName);
  return list.map((item) =>
    item.id === id && name ? { ...item, name: uniqueName(list, name, id) } : item
  );
}

export function removePreset<T>(list: readonly OwnPreset<T>[], id: string) {
  return list.filter((item) => item.id !== id);
}

/** Reads what the browser kept; whatever is malformed is dropped rather than trusted. */
export function parsePresets<T>(
  raw: unknown,
  parseValue: (value: unknown) => T | undefined
): OwnPreset<T>[] {
  if (!Array.isArray(raw)) return [];
  const list: OwnPreset<T>[] = [];
  for (const item of raw as Partial<OwnPreset<unknown>>[]) {
    const value = parseValue(item?.value);
    const name = typeof item?.name === 'string' ? cleanName(item.name) : '';
    if (typeof item?.id === 'string' && name && value !== undefined) {
      list.push({ id: item.id, name, value });
    }
  }
  return list;
}

export function parsePromptPreset(value: unknown): string | undefined {
  return typeof value === 'string' && value.trim() ? value : undefined;
}

/** The suggestions of the prototype's Generate window, as catalogue keys. */
export const PROMPT_SUGGESTIONS = [
  'promptSuggestionRobot',
  'promptSuggestionTeapot',
  'promptSuggestionChest',
  'promptSuggestionMushroom'
] as const;

/** What a model preset sets. Optional keys are left alone when the preset does not name them. */
export interface ModelPresetValue {
  preset: Preset;
  faces: number;
  textureSize: number;
  resolution?: Resolution;
  smoothing?: number;
  sharpness?: number;
  crispMetal?: boolean;
  removeHiddenWalls?: boolean;
  loosePieces?: number;
  closeOpenings?: boolean;
  normalMap?: boolean;
  straighten?: boolean;
  /**
   * The post-process steps that run, in their order (`postProcessKey`): `2d`, `3d,2d`, or empty
   * for none. The settings of each step (the painter, the strength of the head) are left as
   * they are.
   */
  postProcess?: string;
  /** `null` means "the worker's own number". */
  geometrySteps?: number | null;
  geometryGuidance?: number | null;
}

export interface BuiltInModelPreset {
  id: 'all_round' | 'game' | 'rig';
  value: ModelPresetValue;
}

/** The three exports of the prototype: Polyvalent, Jeu / rendu temps réel and Rig / animation. */
export const BUILT_IN_MODEL_PRESETS: readonly BuiltInModelPreset[] = [
  {
    id: 'all_round',
    value: { preset: 'all_round', faces: 500000, textureSize: 4096, closeOpenings: false }
  },
  { id: 'game', value: { preset: 'game', faces: 60000, textureSize: 2048, closeOpenings: false } },
  { id: 'rig', value: { preset: 'game', faces: 50000, textureSize: 2048, closeOpenings: true } }
];

export function effectiveFaces(options: ModelOptions, preset: Preset): number | undefined {
  return options.count === 'preset' ? presetFaces(preset) : options.faces;
}

export function effectiveTextureSize(options: ModelOptions, preset: Preset): number {
  return options.textureSize ?? presetTextureSize(preset);
}

/** The settings to store under a name: every value the form holds, defaults spelled out. */
export function modelPresetOf(
  preset: Preset,
  resolution: Resolution | undefined,
  options: ModelOptions
): ModelPresetValue {
  return {
    preset,
    faces: effectiveFaces(options, preset) ?? presetFaces(preset),
    textureSize: effectiveTextureSize(options, preset),
    ...(resolution !== undefined && { resolution }),
    // An emptied field (null) is saved as the neutral value, so the preset clears an override.
    smoothing: options.smoothing ?? 0,
    sharpness: options.sharpness,
    crispMetal: options.crispMetal,
    removeHiddenWalls: options.removeHiddenWalls,
    loosePieces: options.loosePieces,
    closeOpenings: options.closeOpenings,
    normalMap: options.normalMap,
    straighten: options.straighten,
    postProcess: postProcessKey(options.post),
    geometrySteps: options.geometrySteps ?? null,
    geometryGuidance: options.geometryGuidance ?? null
  };
}

/** The options a preset gives; what it does not name stays as it is. */
export function applyModelPreset(value: ModelPresetValue, options: ModelOptions): ModelOptions {
  const next: ModelOptions = { ...options };
  if (value.faces === presetFaces(value.preset)) next.count = 'preset';
  else Object.assign(next, { count: 'custom', faces: value.faces });
  next.textureSize =
    value.textureSize === presetTextureSize(value.preset) ? undefined : value.textureSize;
  if (value.smoothing !== undefined) next.smoothing = value.smoothing;
  if (value.sharpness !== undefined) next.sharpness = value.sharpness;
  if (value.crispMetal !== undefined) next.crispMetal = value.crispMetal;
  if (value.removeHiddenWalls !== undefined) next.removeHiddenWalls = value.removeHiddenWalls;
  if (value.loosePieces !== undefined) next.loosePieces = value.loosePieces;
  if (value.closeOpenings !== undefined) next.closeOpenings = value.closeOpenings;
  if (value.normalMap !== undefined) next.normalMap = value.normalMap;
  if (value.straighten !== undefined) next.straighten = value.straighten;
  if (value.postProcess !== undefined) {
    next.post = withPostProcessKey(options.post, value.postProcess);
  }
  if (value.geometrySteps !== undefined) next.geometrySteps = value.geometrySteps ?? undefined;
  if (value.geometryGuidance !== undefined) {
    next.geometryGuidance = value.geometryGuidance ?? undefined;
  }
  return next;
}

/** Whether the form holds exactly what the preset sets (only the values it names count). */
export function matchesModelPreset(
  value: ModelPresetValue,
  preset: Preset,
  resolution: Resolution | undefined,
  options: ModelOptions
): boolean {
  const current = modelPresetOf(preset, resolution, options);
  return (Object.keys(value) as (keyof ModelPresetValue)[]).every(
    (key) => current[key] === value[key] || (key === 'resolution' && resolution === undefined)
  );
}

function isNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

function optionalNumber(value: unknown) {
  return isNumber(value) ? value : undefined;
}

function optionalFlag(value: unknown) {
  return typeof value === 'boolean' ? value : undefined;
}

function nullableNumber(value: unknown) {
  return value === null ? null : optionalNumber(value);
}

/**
 * What a preset saved before the post-process list says of it: it kept two flags, and a 3D
 * repaint then ran alone whatever the other said.
 */
function legacyPostProcess(value: Record<string, unknown>): string | undefined {
  if (value.repaint === true) return '3d';
  if (typeof value.reproject !== 'boolean') return undefined;
  return value.reproject ? '2d' : '';
}

export function parseModelPreset(raw: unknown): ModelPresetValue | undefined {
  const value = raw as Record<string, unknown> | null;
  const preset = value?.preset === 'game' || value?.preset === 'all_round' ? value.preset : null;
  if (!preset || !isNumber(value?.faces) || !isNumber(value.textureSize)) return undefined;
  const resolution = RESOLUTIONS.find((option) => option === value.resolution);
  return {
    preset,
    faces: value.faces,
    textureSize: value.textureSize,
    ...(resolution !== undefined && { resolution }),
    ...pickDefined({
      smoothing: optionalNumber(value.smoothing),
      sharpness: optionalNumber(value.sharpness),
      crispMetal: optionalFlag(value.crispMetal),
      removeHiddenWalls: optionalFlag(value.removeHiddenWalls),
      loosePieces: optionalNumber(value.loosePieces),
      closeOpenings: optionalFlag(value.closeOpenings),
      normalMap: optionalFlag(value.normalMap),
      straighten: optionalFlag(value.straighten),
      postProcess: postProcessKeyOf(value.postProcess) ?? legacyPostProcess(value),
      geometrySteps: nullableNumber(value.geometrySteps),
      geometryGuidance: nullableNumber(value.geometryGuidance)
    })
  };
}

function pickDefined<T extends object>(value: T): Partial<T> {
  return Object.fromEntries(
    Object.entries(value).filter(([, item]) => item !== undefined)
  ) as Partial<T>;
}

/** A face count the user can pick with one button; its name and weight come from the catalogue. */
export interface FaceLevel {
  id: 'rig' | 'game' | 'all_round' | 'high' | 'very_high' | 'maximum';
  faces: number;
}

/** The prototype's three counts, then the higher ones the shape worker now accepts. */
export const FACE_LEVELS: readonly FaceLevel[] = [
  { id: 'rig', faces: 50000 },
  { id: 'game', faces: 60000 },
  { id: 'all_round', faces: 500000 },
  { id: 'high', faces: 1000000 },
  { id: 'very_high', faces: 2000000 },
  { id: 'maximum', faces: 4000000 }
];

/** The levels the task accepts: a button must never offer a number the worker would refuse. */
export function faceLevelsWithin(range: { min: number; max: number }): FaceLevel[] {
  return FACE_LEVELS.filter((level) => level.faces >= range.min && level.faces <= range.max);
}

export function faceLevelOf(faces: number | undefined): FaceLevel | undefined {
  return FACE_LEVELS.find((level) => level.faces === faces);
}

/** The care of the geometry: the number of sampling steps of the shape model. */
export const CARE_LEVELS = [
  { id: 'standard', steps: 12 },
  { id: 'thorough', steps: 25 }
] as const;
export type CareLevel = (typeof CARE_LEVELS)[number];

/** No number typed means the worker's own 12 steps, which is the standard care. */
export function careOf(steps: number | undefined): CareLevel | undefined {
  return CARE_LEVELS.find((level) => level.steps === (steps ?? CARE_LEVELS[0].steps));
}

/** The steps to put in the form for a care level: the standard one is left to the worker. */
export function careSteps(level: CareLevel): number | undefined {
  return level.id === 'standard' ? undefined : level.steps;
}
