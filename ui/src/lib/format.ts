// Number and date formatting. Separators and relative-time wording come from `Intl`, so they
// follow the interface language without any text in the catalogues.
import type { Language } from './i18n';

const KILO = 1000;
const BYTE_UNITS = ['byte', 'kilobyte', 'megabyte', 'gigabyte'] as const;

/** File sizes in decimal units, as file managers show them: "347 kB", "347 ko" in French. */
export function formatBytes(bytes: number, language: Language): string {
  let value = bytes;
  let unit = 0;
  while (value >= KILO && unit < BYTE_UNITS.length - 1) {
    value /= KILO;
    unit += 1;
  }
  return new Intl.NumberFormat(language, {
    style: 'unit',
    unit: BYTE_UNITS[unit],
    unitDisplay: 'short',
    maximumFractionDigits: unit === 0 ? 0 : 1
  }).format(value);
}

/** Memory in mebibytes, which is how the protocol reports it. `units` carries the unit names. */
export function formatMebibytes(
  mebibytes: number,
  language: Language,
  units: { mebibyte: string; gibibyte: string }
): string {
  const gibibytes = mebibytes >= 1024;
  const number = new Intl.NumberFormat(language, { maximumFractionDigits: 1 }).format(
    gibibytes ? mebibytes / 1024 : mebibytes
  );
  return `${number} ${gibibytes ? units.gibibyte : units.mebibyte}`;
}

/** "850 ms", "3.9 s", "1 min 12 s". Unit symbols are the same in every language. */
export function formatDuration(milliseconds: number, language: Language): string {
  const number = (value: number, digits: number) =>
    new Intl.NumberFormat(language, { maximumFractionDigits: digits }).format(value);
  if (milliseconds < 1000) return `${number(milliseconds, 0)} ms`;
  if (milliseconds < 60_000) return `${number(milliseconds / 1000, 1)} s`;
  const totalSeconds = Math.round(milliseconds / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  return `${number(minutes, 0)} min ${number(totalSeconds % 60, 0)} s`;
}

const RELATIVE_STEPS: readonly [Intl.RelativeTimeFormatUnit, number][] = [
  ['day', 86_400],
  ['hour', 3600],
  ['minute', 60]
];

/** "now", "5 minutes ago", "yesterday": the largest unit that fits. Times in the future count as now. */
export function formatRelativeTime(timestamp: number, now: number, language: Language): string {
  const formatter = new Intl.RelativeTimeFormat(language, { numeric: 'auto' });
  const seconds = Math.max(0, Math.round((now - timestamp) / 1000));
  if (seconds < 45) return formatter.format(0, 'second');
  for (const [unit, size] of RELATIVE_STEPS) {
    if (seconds >= size) return formatter.format(-Math.floor(seconds / size), unit);
  }
  return formatter.format(-1, 'minute');
}

/** A fraction from 0 to 1 as a percentage: "42 %" in French, "42%" in English. */
export function formatPercent(fraction: number, language: Language): string {
  return new Intl.NumberFormat(language, { style: 'percent', maximumFractionDigits: 0 }).format(
    Math.min(1, Math.max(0, fraction))
  );
}

/** A value of `result.metadata`, whose shape depends on the task, as text. */
export function formatFact(value: unknown): string {
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return JSON.stringify(value) ?? '';
}
