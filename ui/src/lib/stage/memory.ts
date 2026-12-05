import type { SystemInfo, WorkerInfo } from '../api/types';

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
