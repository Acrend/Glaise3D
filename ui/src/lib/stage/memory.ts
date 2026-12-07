import type { MemoryNeed, ModelDescriptor, SystemInfo, WorkerInfo } from '../api/types';

export const memoryKinds = ['vram', 'ram'] as const;
export type MemoryKind = (typeof memoryKinds)[number];

export function memoryMeters(
  workers: readonly WorkerInfo[],
  budget: SystemInfo['budget'],
  hardware: SystemInfo['hardware'],
  mode: SystemInfo['mode'] | undefined
) {
  let vram: number | undefined;
  let ram: number | undefined;
  let vramWithoutModel = 0;
  let gpu;
  for (const worker of workers) {
    const report = worker.status?.memory;
    if (!worker.reachable || !report) continue;
    vram = (vram ?? 0) + report.vram_used_mb;
    ram = (ram ?? 0) + report.ram_used_mb;
    if (worker.status?.model.placement !== 'gpu') vramWithoutModel += report.vram_used_mb;
    if (report.gpu && (!hardware?.gpu || report.gpu.name === hardware.gpu)) gpu ??= report.gpu;
  }
  const capacity = hardware?.vram_total_mb ?? gpu?.vram_total_mb;
  const cardUsed =
    mode === 'live' && gpu && gpu.vram_total_mb === capacity
      ? gpu.vram_total_mb - gpu.vram_free_mb
      : undefined;
  // The simulator reports free VRAM per worker. Only a live driver can give whole-card usage.
  const other =
    cardUsed !== undefined &&
    vram !== undefined &&
    cardUsed >= vram &&
    workers.every((worker) => worker.reachable && worker.status?.memory)
      ? cardUsed - vram
      : undefined;
  return {
    vram: { ...meter(vram, capacity, budget?.vram_mb, other), vramWithoutModel },
    ram: meter(ram, hardware?.ram_total_mb ?? undefined, budget?.ram_mb)
  };
}

export function memoryReserve(total: number, limit: number) {
  return Math.max(0, total - limit);
}

function meter(glaise?: number, total?: number, limit?: number, other?: number) {
  const used = glaise === undefined ? undefined : glaise + (other ?? 0);
  const reserve =
    total !== undefined && limit !== undefined ? memoryReserve(total, limit) : undefined;
  const percent = (amount?: number) =>
    total && amount ? Math.min(100, (100 * amount) / total) : 0;
  return {
    used,
    glaise,
    total,
    limit,
    other,
    reserve,
    usedPercent: percent(used),
    glaisePercent: percent(glaise),
    otherPercent: percent(other),
    reservePercent: percent(reserve),
    over: limit !== undefined && glaise !== undefined && glaise > limit
  };
}

/** Match the planner: prefer the full peak, then try the optional reduced peak. */
export function fits(
  model: ModelDescriptor | undefined,
  budget: SystemInfo['budget']
): 'full' | 'reduced' | 'none' | 'unknown' {
  if (!model || !budget) return 'unknown';
  const within = (need: MemoryNeed) =>
    need.vram_mb <= budget.vram_mb && need.ram_mb <= budget.ram_mb;
  if (within(model.memory)) return 'full';
  return model.reduced_memory && within(model.reduced_memory) ? 'reduced' : 'none';
}
