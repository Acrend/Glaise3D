import { describe, expect, it } from 'vitest';
import {
  formatBytes,
  formatDuration,
  formatFact,
  formatMebibytes,
  formatPercent,
  formatRelativeTime
} from './format';

// Intl may put a no-break space between a number and its unit: compare with normal spaces.
const plain = (text: string) => text.replace(/[  ]/g, ' ');

describe('formatBytes', () => {
  it('picks the unit that keeps the number short', () => {
    expect(plain(formatBytes(512, 'en'))).toBe('512 byte');
    expect(plain(formatBytes(347_000, 'en'))).toBe('347 kB');
    expect(plain(formatBytes(1_520_000, 'en'))).toBe('1.5 MB');
  });

  it('follows the language', () => {
    expect(plain(formatBytes(347_000, 'fr'))).toBe('347 ko');
  });
});

describe('formatMebibytes', () => {
  const units = { mebibyte: 'MiB', gibibyte: 'GiB' };

  it('stays in MiB below one GiB', () => {
    expect(formatMebibytes(512, 'en', units)).toBe('512 MiB');
  });

  it('switches to GiB with a localised decimal separator', () => {
    expect(formatMebibytes(17_408, 'en', units)).toBe('17 GiB');
    expect(formatMebibytes(1536, 'fr', { mebibyte: 'Mio', gibibyte: 'Gio' })).toBe('1,5 Gio');
  });
});

describe('formatDuration', () => {
  it('uses milliseconds, seconds, then minutes', () => {
    expect(formatDuration(850, 'en')).toBe('850 ms');
    expect(formatDuration(3900, 'en')).toBe('3.9 s');
    expect(formatDuration(72_000, 'en')).toBe('1 min 12 s');
  });

  it('uses the decimal separator of the language', () => {
    expect(formatDuration(3900, 'fr')).toBe('3,9 s');
  });
});

describe('formatRelativeTime', () => {
  const now = 1_000_000_000_000;

  it('says now for a very recent time and for the future', () => {
    expect(formatRelativeTime(now - 10_000, now, 'en')).toBe('now');
    expect(formatRelativeTime(now + 60_000, now, 'en')).toBe('now');
  });

  it('counts in the largest unit that fits', () => {
    expect(formatRelativeTime(now - 5 * 60_000, now, 'en')).toBe('5 minutes ago');
    expect(formatRelativeTime(now - 3 * 3_600_000, now, 'en')).toBe('3 hours ago');
    expect(formatRelativeTime(now - 86_400_000, now, 'en')).toBe('yesterday');
  });

  it('speaks French', () => {
    expect(formatRelativeTime(now - 5 * 60_000, now, 'fr')).toBe('il y a 5 minutes');
  });
});

describe('formatPercent', () => {
  it('rounds and clamps', () => {
    expect(plain(formatPercent(0.424, 'en'))).toBe('42%');
    expect(plain(formatPercent(1.4, 'fr'))).toBe('100 %');
  });
});

describe('formatFact', () => {
  it('keeps numbers free of separators, so a seed stays readable and copyable', () => {
    expect(formatFact(1543503845)).toBe('1543503845');
  });

  it('shows text as is and anything else as JSON', () => {
    expect(formatFact('draft')).toBe('draft');
    expect(formatFact([1, 2])).toBe('[1,2]');
    expect(formatFact(null)).toBe('null');
  });
});
