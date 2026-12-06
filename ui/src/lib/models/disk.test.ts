import { describe, expect, it } from 'vitest';
import type { FilesState } from '../api/types';
import { distinctDiskMb } from './disk';

function entry(id: string, disk_mb: number, variant_of?: string, state: FilesState = 'complete') {
  return {
    worker: { name: 'image' },
    model: { id, variant_of },
    files: { model: id, state, disk_mb }
  } as unknown as Parameters<typeof distinctDiskMb>[0][number];
}

describe('distinctDiskMb', () => {
  it('adds the models that are complete and ignores the others', () => {
    expect(distinctDiskMb([entry('a', 1000), entry('b', 500, undefined, 'partial')])).toBe(1000);
  });

  it('counts a variant with the same size as its base once', () => {
    expect(distinctDiskMb([entry('base', 8000), entry('nf4', 8000, 'base')])).toBe(8000);
  });

  it('counts the variants computed from the same weights once', () => {
    const entries = [entry('base', 8000), entry('q8', 9000, 'base'), entry('q4', 9000, 'base')];
    expect(distinctDiskMb(entries)).toBe(17000);
  });

  it('counts a variant with files of its own, even when its base is missing', () => {
    expect(
      distinctDiskMb([entry('base', 0, undefined, 'missing'), entry('q4', 3000, 'base')])
    ).toBe(3000);
  });
});

describe('distinctDiskMb with a total reported by the worker', () => {
  function reported(id: string, disk_mb: number, total: number, variant_of?: string) {
    return {
      worker: { name: 'image', status: { files_disk_mb: total } },
      model: { id, variant_of },
      files: { model: id, state: 'complete', disk_mb }
    } as unknown as Parameters<typeof distinctDiskMb>[0][number];
  }

  it('takes the worker total instead of adding models that share files', () => {
    // A base and a variant that both read an 8 GiB encoder: 18 + 13 on their own, 23 together.
    const entries = [reported('base', 18432, 23552), reported('small', 13312, 23552, 'base')];
    expect(distinctDiskMb(entries)).toBe(23552);
  });

  it('adds the estimate of a worker that reports no total', () => {
    const entries = [
      reported('base', 18432, 23552),
      { ...entry('judge', 9000), worker: { name: 'judge' } }
    ];
    expect(distinctDiskMb(entries as Parameters<typeof distinctDiskMb>[0])).toBe(32552);
  });
});
