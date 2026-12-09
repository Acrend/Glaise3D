import type { ModelDescriptor } from '../api/types';
import { language, t } from '../state/language.svelte';

export const fileLabels = {
  missing: 'filesMissing',
  partial: 'filesPartial',
  complete: 'filesComplete',
  running: 'filesDownloading',
  unknown: 'filesUnknown'
} as const;

export function diskSize(mib: number): string {
  const digits = new Intl.NumberFormat(language.current, { maximumFractionDigits: 1 });
  return mib < 1024
    ? t('memoryMib', { value: digits.format(mib) })
    : t('memoryGib', { value: digits.format(mib / 1024) });
}

const roleLabels = {
  image: 'modelsStageImage',
  shape: 'modelsStageShape',
  judge: 'modelsStageJudge',
  rig: 'modelsStageRig',
  animation: 'modelsStageAnimation',
  repaint: 'modelsStageRepaint',
  cutout: 'modelsStageCutout',
  rasteriser: 'modelsStageRasteriser',
  head: 'modelsStageHead',
  projection: 'modelsStageProjection',
  assembly: 'taskAssemblyMerge'
} as const;

/**
 * Whether the Models window may ask for the user's agreement before downloading `model` (it does
 * so when the licence forbids commercial use): when it is one choice among several for its role,
 * or when it is a repaint model (UltraTex, MV-Adapter) or a rasteriser (nvdiffrast, ADR 0057),
 * which no job can ask to fetch, so the window is the only place to agree.
 */
export function consentBeforeDownload(
  model: ModelDescriptor,
  choices: ReadonlySet<string> | undefined
): boolean {
  return (
    model.role === 'repaint' ||
    model.role === 'rasteriser' ||
    (!!choices?.has(model.id) && choices.size > 1)
  );
}

export function roleTitle(role: string) {
  return Object.hasOwn(roleLabels, role) ? t(roleLabels[role as keyof typeof roleLabels]) : role;
}
