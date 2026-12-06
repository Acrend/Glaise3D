import type { LandingText } from './text/en';

// The memory tiers and measurements come from docs/src/content/docs/guide/hardware.md.
export const vramTiers = [8, 12, 16, 24, 32] as const;
export const defaultVram = vramTiers[0];
export const referenceVram = vramTiers[vramTiers.length - 1];

type BudgetText = LandingText['budget'];
interface Job {
  name: keyof BudgetText['jobs'];
  notes: readonly {
    min: (typeof vramTiers)[number];
    text: keyof BudgetText['notes'];
    value: number;
  }[];
}

export const jobs: readonly Job[] = [
  {
    name: 'picture',
    notes: [
      { min: 8, text: 'imageLayers', value: 5 },
      { min: 12, text: 'image', value: 7 },
      { min: 24, text: 'image', value: 3 },
    ],
  },
  { name: 'model', notes: [{ min: 8, text: 'peak', value: 5.1 }] },
  { name: 'detailedModel', notes: [{ min: 12, text: 'peak', value: 9.4 }] },
  { name: 'rig', notes: [{ min: 8, text: 'uncapped', value: 3 }] },
  { name: 'animation', notes: [{ min: 8, text: 'uncapped', value: 1 }] },
  { name: 'judge', notes: [{ min: 16, text: 'judge', value: 9 }] },
  { name: 'chain', notes: [{ min: 24, text: 'chain', value: 64 }] },
];

export function cardName(template: string, vram: number) {
  return template.replace('{vram}', String(vram));
}
