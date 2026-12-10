import { describe, expect, it } from 'vitest';
import type { ModelDescriptor, WorkerInfo } from '../api/types';
import { fits, jobNeed, memoryMeters } from './memory';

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
  const hardware = { gpu: 'GPU', vram_total_mb: 4096, ram_total_mb: 4096 };
  const workers = [
    worker('image', true, 1024, 512),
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

describe('a need that depends on a parameter', () => {
  const painter: ModelDescriptor = {
    id: 'painter',
    title: 'Painter',
    licence: { name: 'MIT', commercial_use: 'allowed' },
    parked_ram_mb: 2000,
    memory: { vram_mb: 14000, ram_mb: 16000 },
    reduced_memory: { vram_mb: 9000, ram_mb: 16000 },
    needs: [
      { param: 'view_size', at_least: 1536, memory: { vram_mb: 19000, ram_mb: 16000 } },
      { param: 'view_size', at_least: 2048, memory: { vram_mb: 26500, ram_mb: 18000 } }
    ]
  };

  it("keeps the model's own figures while no entry is reached", () => {
    expect(jobNeed(painter)).toEqual({ full: painter.memory, reduced: painter.reduced_memory });
    expect(jobNeed(painter, { view_size: 1024 }).full).toEqual(painter.memory);
    expect(jobNeed(painter, { view_size: '2048' }).full).toEqual(painter.memory);
  });

  it('takes the largest figures among the entries reached, as the planner does', () => {
    expect(jobNeed(painter, { view_size: 1536 }).full).toEqual({ vram_mb: 19000, ram_mb: 16000 });
    expect(jobNeed(painter, { view_size: 2048 }).full).toEqual({ vram_mb: 26500, ram_mb: 18000 });
  });

  it('has a reduced mode only when every entry reached has one', () => {
    expect(jobNeed(painter, { view_size: 1536 }).reduced).toBeUndefined();
    const reduced = { vram_mb: 12000, ram_mb: 17000 };
    const [first, second] = painter.needs ?? [];
    const withReduced = { ...painter, needs: [{ ...first!, reduced_memory: reduced }, second!] };
    expect(jobNeed(withReduced, { view_size: 1536 }).reduced).toEqual(reduced);
    expect(jobNeed(withReduced, { view_size: 2048 }).reduced).toBeUndefined();
  });

  it('refuses a job whose parameters ask for more than the budget', () => {
    const budget = { vram_mb: 24000, ram_mb: 64000 };
    expect(fits(painter, budget)).toBe('full');
    expect(fits(painter, budget, { view_size: 1536 })).toBe('full');
    expect(fits(painter, budget, { view_size: 2048 })).toBe('none');
  });
});
