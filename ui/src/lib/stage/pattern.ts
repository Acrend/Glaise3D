import type { GarmentSlot } from './cloth';

export const bases = [
  'upper',
  'lower',
  'back',
  'head',
  'shirt',
  'pants',
  'dress',
  'coat',
  'suit',
  'custom'
] as const;
export type Base = (typeof bases)[number];
export type Point = [number, number];
export const regions = ['body', 'head', 'left_arm', 'right_arm', 'left_leg', 'right_leg'] as const;
export interface Panel {
  region?: (typeof regions)[number];
  points: Point[];
  pins: number[];
  rigid: boolean;
}
export interface Design {
  version: 1;
  base: Base;
  sleeve: number;
  open: boolean;
  hood: boolean;
  collar: boolean;
  cuffs: boolean;
  belt: boolean;
  panels: Panel[];
  seams: number[][];
}

export function designFor(base: Base): Design {
  return {
    version: 1,
    base,
    sleeve: 0.92,
    open: base === 'coat',
    hood: false,
    collar: false,
    cuffs: false,
    belt: false,
    panels: [],
    seams: []
  };
}

export function suggest(words: string, slot: GarmentSlot) {
  const text = words
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');
  const matches: [RegExp, Base][] = [
    [/combinaison|jumpsuit|overall|salopette/, 'suit'],
    [/manteau|veste|jacket|coat|blazer/, 'coat'],
    [/robe|dress/, 'dress'],
    [/pantalon|jean|short(?![ -]?sleeve)|trousers|pants|legging/, 'pants'],
    [/chemise|shirt|sweat|pull|blouse|tunique|hoodie/, 'shirt'],
    [/jupe|skirt/, 'lower'],
    [/cape|cloak/, 'back'],
    [/capuche|hood|bonnet/, 'head'],
    [/debardeur|bustier|tank top/, 'upper']
  ];
  const design = designFor(matches.find(([re]) => re.test(text))?.[1] ?? slot);
  design.hood = design.base !== 'head' && /capuche|hood/.test(text);
  if (/sans manches|sleeveless/.test(text)) design.sleeve = 0;
  else if (/courtes|short.sleeve|t-shirt/.test(text)) design.sleeve = 0.28;
  design.collar = /\bcol\b|collar/.test(text);
  design.cuffs = /poignets|revers|cuffs/.test(text);
  design.belt = /ceinture|belt/.test(text);
  if (/ouvert|open.front/.test(text)) design.open = true;
  const length =
    /short|court/.test(text) && design.base === 'pants'
      ? 18
      : /long|mi-mollet|calf|pantalon|trousers|jeans/.test(text)
        ? 96
        : 50;
  return { design, length, fullness: /ample|large|loose|wide/.test(text) ? 80 : 50 };
}

export function readDesign(raw: string): Design {
  const data = JSON.parse(raw);
  if (data.version !== 1 || !bases.includes(data.base)) throw Error();
  const result = { ...designFor(data.base), ...data } as Design;
  if (!Array.isArray(result.panels) || result.panels.length > 24 || !Array.isArray(result.seams))
    throw Error();
  if (
    !Number.isFinite(result.sleeve) ||
    result.sleeve < 0 ||
    result.sleeve > 1 ||
    [result.open, result.hood, result.collar, result.cuffs, result.belt].some(
      (x) => typeof x !== 'boolean'
    )
  )
    throw Error();
  for (const p of result.panels) {
    if (
      !Array.isArray(p.points) ||
      p.points.length < 3 ||
      p.points.length > 32 ||
      !p.points.every(
        (q) =>
          Array.isArray(q) &&
          q.length === 2 &&
          q.every((n) => Number.isFinite(n) && n >= 0 && n <= 1)
      )
    )
      throw Error();
    if (p.region && !regions.includes(p.region)) throw Error();
    p.pins ??= [];
    p.rigid ??= false;
    if (
      typeof p.rigid !== 'boolean' ||
      !Array.isArray(p.pins) ||
      p.pins.some((i) => !Number.isInteger(i) || i < 0 || i >= p.points.length) ||
      new Set(p.points.map((q) => q.join(','))).size !== p.points.length
    )
      throw Error();
  }
  const used = new Set<string>();
  for (const seam of result.seams) {
    if (!Array.isArray(seam) || seam.length !== 4 || seam[0] === seam[2]) throw Error();
    for (const start of [0, 2]) {
      const p = seam[start]!,
        e = seam[start + 1]!;
      const edge = p + ',' + e;
      if (
        !Number.isInteger(p) ||
        !Number.isInteger(e) ||
        e < 0 ||
        !result.panels[p]?.points[e] ||
        used.has(edge)
      )
        throw Error();
      used.add(edge);
    }
  }
  return result;
}
