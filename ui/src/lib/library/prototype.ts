import type { components } from '../api/schema';

type Schemas = components['schemas'];
export type PrototypeLibrary = Schemas['PrototypeLibrary'];
export type PrototypeBatch = Schemas['PrototypeImported'];

export interface ImportProgress {
  imported: number;
  skipped: Schemas['SkippedItem'][];
  remaining: number;
}

export function importProgress(previous: ImportProgress, batch: PrototypeBatch): ImportProgress {
  const skipped = new Map(previous.skipped.map((item) => [item.item, item]));
  for (const item of batch.skipped) skipped.set(item.item, item);
  return {
    imported: previous.imported + batch.imported.length,
    skipped: [...skipped.values()],
    remaining: batch.remaining
  };
}
