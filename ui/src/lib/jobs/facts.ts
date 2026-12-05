// The facts a worker records with a result (`result.metadata`), prepared for display. Their
// shape depends on the task: what is known gets a proper format, the rest is shown as it came.
import { formatDuration, formatFact, formatPercent } from '../format';
import type { Language } from '../i18n';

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

/** Whole numbers that grow large and read better with separators; a seed is not one of them. */
const COUNT_FACTS: readonly string[] = ['face_count', 'vertex_count', 'raw_face_count'];

/** Fractions from 0 to 1, shown as percentages. */
const FRACTION_FACTS: readonly string[] = ['uv_coverage'];

/** The facts worth a line, in the order the worker gave them. */
export function shownFacts(metadata: Record<string, unknown> | undefined): [string, unknown][] {
  return Object.entries(metadata ?? {}).filter(([key]) => !LINEAGE_FACTS.includes(key));
}

/** One fact as text, in the language of the interface. */
export function factText(key: string, value: unknown, language: Language): string {
  if (typeof value === 'number') {
    if (COUNT_FACTS.includes(key)) return new Intl.NumberFormat(language).format(value);
    if (FRACTION_FACTS.includes(key)) return formatPercent(value, language);
    if (key === 'duration_s') return formatDuration(value * 1000, language);
  }
  return formatFact(value);
}
