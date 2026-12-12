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
  let gpu;
  for (const worker of workers) {
    const report = worker.status?.memory;
    if (!worker.reachable || !report) continue;
    vram = (vram ?? 0) + report.vram_used_mb;
    ram = (ram ?? 0) + report.ram_used_mb;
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
    vram: meter(vram, capacity, budget?.vram_mb, other),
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

/**
 * The full and reduced needs of a job of `model` with these parameters, as the planner counts
 * them (`job_need` in `glaise-core`): the largest figures among the entries of `needs` whose
 * parameter reaches its threshold, or the model's own when none does. A reduced mode remains only
 * when every such entry has one.
 */
export function jobNeed(
  model: ModelDescriptor,
  params: Record<string, unknown> = {}
): { full: MemoryNeed; reduced: MemoryNeed | undefined } {
  const applying = (model.needs ?? []).filter((entry) => {
    const value = params[entry.param];
    return typeof value === 'number' && value >= entry.at_least;
  });
  if (applying.length === 0) {
    return { full: model.memory, reduced: model.reduced_memory ?? undefined };
  }
  const larger = (a: MemoryNeed, b: MemoryNeed): MemoryNeed => ({
    vram_mb: Math.max(a.vram_mb, b.vram_mb),
    ram_mb: Math.max(a.ram_mb, b.ram_mb)
  });
  const reduced = applying.every((entry) => entry.reduced_memory)
    ? applying.map((entry) => entry.reduced_memory as MemoryNeed).reduce(larger)
    : undefined;
  return { full: applying.map((entry) => entry.memory).reduce(larger), reduced };
}

/**
 * Match the planner: prefer the full peak, then try the optional reduced peak. `params` are the
 * parameters of the job, for a model whose need depends on one of them.
 */
export function fits(
  model: ModelDescriptor | undefined,
  budget: SystemInfo['budget'],
  params?: Record<string, unknown>
): 'full' | 'reduced' | 'none' | 'unknown' {
  if (!model || !budget) return 'unknown';
  const within = (need: MemoryNeed) =>
    need.vram_mb <= budget.vram_mb && need.ram_mb <= budget.ram_mb;
  const need = jobNeed(model, params);
  if (within(need.full)) return 'full';
  return need.reduced && within(need.reduced) ? 'reduced' : 'none';
}
