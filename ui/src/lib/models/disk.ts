import type { ModelEntry } from './workflows';

/**
 * Mebibytes the complete models occupy, without counting one set of files twice.
 *
 * The API reports a size per model, not which files two models share. A lighter version computed
 * from the original weights (or one that reuses its base's files) reports the same size as its
 * base, so a variant whose size equals its base's, or another counted variant of the same base,
 * is taken as the same files and counted once. A variant whose size differs is counted in full:
 * if it also reuses part of its base, the total is slightly too high.
 */
export function distinctDiskMb(
  entries: readonly Pick<ModelEntry, 'worker' | 'model' | 'files'>[]
): number {
  const complete = entries.filter(({ files }) => files?.state === 'complete');
  const sizeOf = (worker: string, id: string | null | undefined) =>
    complete.find((entry) => entry.worker.name === worker && entry.model.id === id)?.files?.disk_mb;
  const counted = new Set<string>();
  let total = 0;
  for (const { worker, model, files } of complete) {
    const size = files?.disk_mb ?? 0;
    if (model.variant_of) {
      const key = `${worker.name}/${model.variant_of}/${size}`;
      if (sizeOf(worker.name, model.variant_of) === size || counted.has(key)) continue;
      counted.add(key);
    }
    total += size;
  }
  return total;
}
