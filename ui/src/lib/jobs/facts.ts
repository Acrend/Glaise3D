// The facts a worker records with a result (`result.metadata`), prepared for display. Their
// shape depends on the task: what is known gets a proper format, the rest is shown as it came.
import { formatDuration, formatFact, formatPercent } from '../format';
import type { Language, MessageKey } from '../i18n';
import { presetTextureSize } from './model-settings';
import { EXPORT_TASK, SHAPE_TASK } from './params';

/**
 * Facts that only repeat the file a job started from. The line of the creation already shows
 * where a result comes from, with words instead of a path.
 */
const LINEAGE_FACTS: readonly string[] = [
  'source_image',
  'source_latent',
  'source_model',
  'source_rig'
];

/**
 * Facts the workers record for diagnosis: the camera found for Pixal3D, the scores of every try,
 * the widths of the bands of an atlas. They help when a result is studied from the API, and mean
 * nothing on a card. The engine is the model, which the identity card names; the seconds are the
 * time of the job, which the viewer shows; a review has a panel of its own.
 */
const DIAGNOSTIC_FACTS: readonly string[] = [
  'review',
  'engine',
  'camera',
  'decimation_silhouette_iou',
  'bands',
  'seconds',
  'method',
  'measures',
  'scores',
  'retouches'
];

/** Words for the facts the workers report. Any other key is shown as it came. */
export const FACT_LABELS: Readonly<Record<string, MessageKey>> = {
  prompt: 'promptLabel',
  framing: 'framingLegend',
  prompt_sent: 'metaPromptSent',
  imported_from: 'prototypeSource',
  role: 'metaPictureRole',
  view: 'metaPictureView',
  mirror: 'metaMirror',
  key: 'metaKeyColour',
  normal_map: 'normalMap',
  straighten: 'straighten',
  reproject: 'reproject',
  instruction: 'instructionLabel',
  subject: 'characterSubject',
  precision: 'characterPrecision',
  pose: 'poseLabel',
  keep_held: 'keepHeld',
  seed: 'metaSeed',
  resolution: 'metaResolution',
  width: 'metaWidth',
  height: 'metaHeight',
  face_count: 'metaFaces',
  vertex_count: 'metaVertices',
  // The assembly worker names its counts more briefly.
  faces: 'metaFaces',
  vertices: 'metaVertices',
  preset: 'metaPreset',
  texture_size: 'metaTextureSize',
  raw_face_count: 'metaRawFaces',
  requested_face_count: 'metaRequestedFaces',
  yaw_degrees: 'metaYaw',
  reprojection: 'metaReprojection',
  uv_coverage: 'metaUvCoverage',
  pieces: 'pieces',
  atlas: 'metaAtlas',
  bone_count: 'metaBones',
  bones_merged: 'metaBonesMerged',
  steps: 'metaSteps',
  smoothing_passes: 'metaSmoothingPasses',
  tries: 'metaTries',
  duration_s: 'metaClipLength',
  loop: 'metaLoop'
};

const LOCALIZED_NUMBER_FACTS: readonly string[] = [
  'face_count',
  'vertex_count',
  'faces',
  'vertices',
  'raw_face_count',
  'requested_face_count',
  'texture_size',
  'atlas',
  'sharpness'
];

/** Angles in degrees. */
const DEGREE_FACTS: readonly string[] = ['yaw_degrees'];

/** Fractions from 0 to 1, shown as percentages. */
const FRACTION_FACTS: readonly string[] = ['uv_coverage'];

const SHAPE_SETTING_KEYS = ['texture_size', 'smoothing', 'sharpness', 'crisp_metal'] as const;
type ShapeSetting = (typeof SHAPE_SETTING_KEYS)[number];

function isShapeTask(task: string | undefined): boolean {
  return task === SHAPE_TASK || task === EXPORT_TASK;
}

/** The facts worth a line, in the order the worker gave them. */
export function shownFacts(
  metadata: Record<string, unknown> | undefined,
  task?: string
): [string, unknown][] {
  return Object.entries(metadata ?? {}).filter(
    ([key]) =>
      !LINEAGE_FACTS.includes(key) &&
      !DIAGNOSTIC_FACTS.includes(key) &&
      !(isShapeTask(task) && SHAPE_SETTING_KEYS.some((setting) => setting === key))
  );
}

/** The advanced settings worth showing in the identity card of a shape result. */
export function shapeSettingFacts(
  task: string,
  metadata: Record<string, unknown> | undefined,
  params: unknown
): [ShapeSetting, number | boolean][] {
  if (!isShapeTask(task) || !metadata) return [];
  const { texture_size, smoothing, sharpness, crisp_metal } = metadata;
  const requested = params as { preset?: unknown; texture_size?: unknown } | null;
  const preset = (metadata.preset ?? requested?.preset) === 'game' ? 'game' : 'all_round';
  // The result records the actual size even for a preset. The request tells if it was set explicitly.
  const values = {
    texture_size:
      typeof texture_size === 'number' &&
      (typeof requested?.texture_size === 'number' || texture_size !== presetTextureSize(preset))
        ? texture_size
        : undefined,
    smoothing: typeof smoothing === 'number' && smoothing > 0 ? smoothing : undefined,
    sharpness: typeof sharpness === 'number' && sharpness > 0 ? sharpness : undefined,
    crisp_metal: crisp_metal === true ? true : undefined
  };
  return SHAPE_SETTING_KEYS.flatMap((key) => {
    const value = values[key];
    return value === undefined ? [] : [[key, value]];
  });
}

/** One fact as text, in the language of the interface. */
export function factText(key: string, value: unknown, language: Language): string {
  if (typeof value === 'number') {
    if (LOCALIZED_NUMBER_FACTS.includes(key)) {
      return new Intl.NumberFormat(language).format(value);
    }
    if (FRACTION_FACTS.includes(key)) return formatPercent(value, language);
    if (DEGREE_FACTS.includes(key)) {
      return new Intl.NumberFormat(language, {
        style: 'unit',
        unit: 'degree',
        unitDisplay: 'narrow'
      }).format(value);
    }
    if (key === 'duration_s') return formatDuration(value * 1000, language);
  }
  return formatFact(value);
}

/**
 * Whether the source picture was projected onto the texture. The shape worker reports the
 * projection as an object (`accepted`, and why it was skipped or how well it fitted); the card
 * only says yes or no.
 */
export function reprojectionAccepted(value: unknown): boolean | undefined {
  if (!value || typeof value !== 'object' || !('accepted' in value)) return undefined;
  return value.accepted === true;
}
