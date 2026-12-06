// The facts a worker records with a result (`result.metadata`), prepared for display. Their
// shape depends on the task: what is known gets a proper format, the rest is shown as it came.
import { formatDuration, formatFact, formatPercent } from '../format';
import type { Language } from '../i18n';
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

const LOCALIZED_NUMBER_FACTS: readonly string[] = [
  'face_count',
  'vertex_count',
  'raw_face_count',
  'texture_size',
  'sharpness'
];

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
    if (key === 'duration_s') return formatDuration(value * 1000, language);
  }
  return formatFact(value);
}
