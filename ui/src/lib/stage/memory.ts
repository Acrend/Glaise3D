import type { MemoryNeed, ModelDescriptor, SystemInfo, WorkerInfo } from '../api/types';

export function memoryMeters(workers: readonly WorkerInfo[], budget: SystemInfo['budget']) {
  let vram = 0;
  let ram = 0;
  for (const worker of workers) {
    if (!worker.reachable || !worker.status?.memory) continue;
    vram += worker.status.memory.vram_used_mb;
    ram += worker.status.memory.ram_used_mb;
  }
  return { vram: meter(vram, budget?.vram_mb), ram: meter(ram, budget?.ram_mb) };
}

function meter(used: number, total?: number) {
  return {
    used,
    total,
    fraction: total === undefined ? 0 : total > 0 ? Math.min(1, used / total) : Number(used > 0),
    over: total !== undefined && used > total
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
