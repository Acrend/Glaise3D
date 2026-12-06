import type { ModelEntry } from './workflows';

/**
 * Mebibytes the models occupy, without counting one set of files twice.
 *
 * A worker that reports `files_disk_mb` gives its own total, with every shared file counted
 * once: it is used as it is. For an older worker the API reports a size per model, not which
 * files two models share, so the total is estimated from the complete models. A lighter version
 * computed from the original weights reports the same size as its base, so a variant whose size
 * equals its base's, or another counted variant of the same base, is taken as the same files and
 * counted once. A variant whose size differs is counted in full: if it also reuses part of its
 * base, the estimate is too high.
 */
export function distinctDiskMb(
  entries: readonly Pick<ModelEntry, 'worker' | 'model' | 'files'>[]
): number {
  const reported = new Map<string, number>();
  for (const { worker } of entries) {
    const total = worker.status?.files_disk_mb;
    if (total != null) reported.set(worker.name, total);
  }
  const complete = entries.filter(
    ({ worker, files }) => files?.state === 'complete' && !reported.has(worker.name)
  );
  const sizeOf = (worker: string, id: string | null | undefined) =>
    complete.find((entry) => entry.worker.name === worker && entry.model.id === id)?.files?.disk_mb;
  const counted = new Set<string>();
  let total = [...reported.values()].reduce((sum, size) => sum + size, 0);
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
