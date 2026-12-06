import { ATLAS_SIZES, type AssemblyPart, type Atlas } from './pieces';
import { isTransform, type Transform } from './transforms';

const key = (master: string) => `glaise3d.assembly.${master}`;

export interface AssemblyDraft {
  parts: AssemblyPart[];
  atlas: Atlas;
}

export function snapshotDraft(input: readonly AssemblyPart[], draft: AssemblyDraft) {
  return {
    inputs: input.map(({ id, model }) => ({ id, model })),
    atlas: draft.atlas,
    entries: draft.parts.map(({ id, transform }) => ({ id, transform }))
  };
}

export function restoreDraft(input: AssemblyPart[], saved: unknown): AssemblyDraft {
  const initial: AssemblyDraft = { parts: input, atlas: 4096 };
  const draft = saved as ReturnType<typeof snapshotDraft> | null;
  if (!Array.isArray(draft?.inputs) || !Array.isArray(draft.entries)) return initial;
  if (
    input.length !== draft.inputs.length ||
    input.some(
      (part) => !draft.inputs.some((old) => old?.id === part.id && old.model === part.model)
    )
  )
    return initial;

  const found = new Map<string, Transform>();
  for (const entry of draft.entries) {
    if (typeof entry?.id !== 'string' || found.has(entry.id) || !isTransform(entry.transform))
      return initial;
    found.set(entry.id, entry.transform);
  }
  const parts = input.flatMap((part) => {
    const transform = found.get(part.id);
    return transform ? [{ ...part, transform }] : [];
  });
  return { parts, atlas: ATLAS_SIZES.find((size) => size === draft.atlas) ?? initial.atlas };
}

export function readDraft(master: string, input: AssemblyPart[]): AssemblyDraft {
  try {
    return restoreDraft(input, JSON.parse(localStorage.getItem(key(master)) ?? 'null'));
  } catch {
    return restoreDraft(input, null);
  }
}

export function saveDraft(master: string, input: readonly AssemblyPart[], draft: AssemblyDraft) {
  try {
    localStorage.setItem(key(master), JSON.stringify(snapshotDraft(input, draft)));
  } catch {
    // The editor still keeps the draft for this session.
  }
}
