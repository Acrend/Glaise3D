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
  cutout: 'modelsStageCutout',
  rasteriser: 'modelsStageRasteriser',
  assembly: 'taskAssemblyMerge'
} as const;

export function roleTitle(role: string) {
  return Object.hasOwn(roleLabels, role) ? t(roleLabels[role as keyof typeof roleLabels]) : role;
}
