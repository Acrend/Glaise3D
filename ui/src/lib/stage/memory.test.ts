import { describe, expect, it } from 'vitest';
import type { ModelDescriptor, WorkerInfo } from '../api/types';
import { fits, memoryMeters } from './memory';

function worker(
  name: string,
  reachable: boolean,
  vram: number,
  ram: number,
  placement: 'none' | 'gpu' = 'none'
): WorkerInfo {
  return {
    name,
    reachable,
    status: {
      name,
      busy: false,
      model: { placement },
      memory: { vram_used_mb: vram, ram_used_mb: ram }
    }
  };
}

describe('memory meters', () => {
  const hardware = { gpu: 'GPU', vram_total_mb: 4096, ram_total_mb: 4096 };
  const workers = [
    worker('image', true, 1024, 512, 'gpu'),
    worker('shape', true, 512, 2048),
    worker('rig', false, 4096, 4096),
    { name: 'review', reachable: true }
  ];

  it('sums reachable reports against physical capacity and hatches the reserve', () => {
    expect(memoryMeters(workers, { vram_mb: 3072, ram_mb: 2048 }, hardware, 'demo')).toMatchObject({
      vram: { used: 1536, total: 4096, usedPercent: 37.5, reservePercent: 25, over: false },
      ram: { used: 2560, total: 4096, usedPercent: 62.5, reservePercent: 50, over: true }
    });
  });

  it('shows physical usage without a limit and preserves unknown measurements', () => {
    expect(memoryMeters(workers, null, hardware, 'live').vram).toMatchObject({
      used: 1536,
      usedPercent: 37.5,
      reserve: undefined,
      over: false
    });
    expect(memoryMeters([], null, hardware, 'live').vram.used).toBeUndefined();
    expect(memoryMeters(workers, null, null, 'live').vram.usedPercent).toBe(0);
  });

  it('counts VRAM still reported by reachable workers without a GPU model', () => {
    expect(memoryMeters(workers, null, hardware, 'live').vram.vramWithoutModel).toBe(512);
  });

  it('uses the live driver for other programs, excluding simulated or incomplete figures', () => {
    const image = worker('image', true, 1024, 512);
    image.status!.memory!.gpu = { name: 'GPU', vram_total_mb: 4096, vram_free_mb: 2048 };
    expect(memoryMeters([image], null, hardware, 'live').vram).toMatchObject({
      used: 2048,
      glaise: 1024,
      other: 1024,
      otherPercent: 25
    });
    expect(memoryMeters([image], null, hardware, 'demo').vram.other).toBeUndefined();
    expect(memoryMeters([image, workers[2]!], null, hardware, 'live').vram.other).toBeUndefined();
  });

  it('keeps the zero budget and clamps the bar to physical capacity', () => {
    const smallCard = { ...hardware, vram_total_mb: 1024 };
    expect(memoryMeters(workers, { vram_mb: 0, ram_mb: 0 }, smallCard, 'demo').vram).toMatchObject({
      limit: 0,
      usedPercent: 100,
      reservePercent: 100,
      over: true
    });
  });
});

describe('fits', () => {
  const model: ModelDescriptor = {
    id: 'image',
    title: 'Image',
    licence: { name: 'MIT', commercial_use: 'allowed' },
    parked_ram_mb: 2000,
    memory: { vram_mb: 8000, ram_mb: 3000 },
    reduced_memory: { vram_mb: 4000, ram_mb: 5000 }
  };

  it('prefers full memory when both fits are possible', () => {
    expect(fits(model, { vram_mb: 8000, ram_mb: 5000 })).toBe('full');
  });

  it('uses the reduced peak only when both limits allow it', () => {
    expect(fits(model, { vram_mb: 4000, ram_mb: 5000 })).toBe('reduced');
    expect(fits(model, { vram_mb: 4000, ram_mb: 4999 })).toBe('none');
  });

  it('uses the declared full peak when there is no reduced option', () => {
    expect(fits({ ...model, reduced_memory: null }, { vram_mb: 7999, ram_mb: 5000 })).toBe('none');
  });

  it('does not prevent a job until both model and budget are known', () => {
    expect(fits(undefined, { vram_mb: 0, ram_mb: 0 })).toBe('unknown');
    expect(fits(model, null)).toBe('unknown');
  });
});
