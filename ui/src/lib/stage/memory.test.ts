import { describe, expect, it } from 'vitest';
import type { WorkerInfo } from '../api/types';
import { memoryMeters } from './memory';

function worker(name: string, reachable: boolean, vram: number, ram: number): WorkerInfo {
  return {
    name,
    reachable,
    status: {
      name,
      busy: false,
      model: { placement: 'none' },
      memory: { vram_used_mb: vram, ram_used_mb: ram }
    }
  };
}

describe('memory meters', () => {
  const workers = [
    worker('image', true, 1024, 512),
    worker('shape', true, 512, 2048),
    worker('rig', false, 4096, 4096),
    { name: 'review', reachable: true }
  ];

  it('sums only reachable reports and clamps an over-budget bar', () => {
    expect(memoryMeters(workers, { vram_mb: 3072, ram_mb: 2048 })).toEqual({
      vram: { used: 1536, total: 3072, fraction: 0.5, over: false },
      ram: { used: 2560, total: 2048, fraction: 1, over: true }
    });
  });

  it('reports usage with an empty bar when there is no budget', () => {
    expect(memoryMeters(workers, null).vram).toEqual({
      used: 1536,
      total: undefined,
      fraction: 0,
      over: false
    });
  });

  it('handles a zero limit without dividing by zero', () => {
    expect(memoryMeters(workers, { vram_mb: 0, ram_mb: 0 }).vram.fraction).toBe(1);
    expect(memoryMeters([], { vram_mb: 0, ram_mb: 0 }).vram.fraction).toBe(0);
  });
});
