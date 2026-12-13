import type { GarmentSlot } from './cloth';

export const bases = [
  'upper',
  'lower',
  'back',
  'head',
  'hat',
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
const shapes = {
  neckline: ['crew', 'v', 'boat', 'slit'],
  hem: ['crop', 'curved'],
  sleeveShape: ['bell', 'bishop'],
  legShape: ['straight', 'wide', 'bootcut', 'flare'],
  skirtShape: ['circle', 'aline', 'maxi', 'trumpet']
} as const;
type Shape = keyof typeof shapes;
export const cutKeys = Object.keys(shapes) as Shape[];
export type Design = { [K in Shape]?: (typeof shapes)[K][number] } & {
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
};

const coverage: Record<Exclude<Base, 'custom'>, readonly GarmentSlot[]> = {
  upper: ['upper'],
  lower: ['lower'],
  head: ['head'],
  hat: ['head'],
  back: ['back', 'upper'],
  shirt: ['upper'],
  pants: ['lower'],
  dress: ['upper', 'lower'],
  coat: ['upper', 'lower'],
  suit: ['upper', 'lower']
};

export function basesFor(slot: GarmentSlot) {
  return bases.filter((base) => base === 'custom' || coverage[base][0] === slot);
}

export function patternZones(slot: GarmentSlot, design: Design) {
  const zones = design.base === 'custom' ? [slot] : [...coverage[design.base]];
  if (design.hood && (zones.includes('upper') || zones.includes('back'))) zones.push('head');
  return zones;
}

export function panelRegions(slot: GarmentSlot, design: Design) {
  const zones = patternZones(slot, design);
  return regions.filter((region) =>
    region === 'head'
      ? zones.includes('head')
      : region.endsWith('_leg')
        ? zones.includes('lower')
        : region.endsWith('_arm')
          ? zones.includes('upper') || zones.includes('back')
          : zones.some((zone) => zone !== 'head')
  );
}

export function compatiblePattern(slot: GarmentSlot, design: Design) {
  const zones = patternZones(slot, design);
  const fitting = panelRegions(slot, design);
  const hoodAllowed =
    design.base !== 'head' &&
    design.base !== 'hat' &&
    (zones.includes('upper') || zones.includes('back'));
  return (
    zones[0] === slot &&
    (!design.hood || hoodAllowed) &&
    design.panels.every(
      ({ region = 'body', points }) =>
        fitting.includes(region) &&
        (region !== 'body' || slot !== 'lower' || points.every(([, height]) => height <= 0.7))
    )
  );
}

export function garmentDesign(slot: GarmentSlot, raw?: string) {
  if (raw) {
    try {
      return readDesign(raw);
    } catch {
      return designFor(slot);
    }
  }
  return designFor(slot);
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

// Presets expand into existing portable cuts and form settings.
function preset<K extends string>(
  key: K,
  base: Exclude<Base, 'custom'>,
  length: number,
  fullness: number,
  match: RegExp,
  details: Partial<Design> = {},
  pleats = 0,
  straps = true
) {
  return { key, base, match, details, length, fullness, pleats, straps };
}

export const presets = [
  preset(
    'crew',
    'shirt',
    62,
    25,
    /\b(?:t[ -]?shirt ras du cou|crew neck t[ -]?shirt)\b/,
    { sleeve: 0.3, neckline: 'crew' },
    0
  ),
  preset(
    'vtee',
    'shirt',
    60,
    32,
    /\b(?:t[ -]?shirt col v|v[ -]?neck t[ -]?shirt)\b/,
    { sleeve: 0.3, neckline: 'v' },
    0
  ),
  preset(
    'boat',
    'shirt',
    65,
    42,
    /\b(?:mariniere|boat neck tee)\b/,
    { sleeve: 0.76, neckline: 'boat' },
    0
  ),
  preset(
    'crop',
    'shirt',
    0,
    55,
    /\b(?:t[ -]?shirt court|cropped tee)\b/,
    { sleeve: 0.34, hem: 'crop' },
    0
  ),
  preset(
    'boxy',
    'shirt',
    42,
    95,
    /\b(?:t[ -]?shirt ample|boxy tee)\b/,
    { sleeve: 0.46, sleeveShape: 'bell' },
    0
  ),
  preset('henley', 'shirt', 70, 30, /\b(?:henley)\b/, { neckline: 'slit', cuffs: true }, 0),
  preset(
    'sweat',
    'shirt',
    68,
    72,
    /\b(?:sweat ras du cou|crew neck sweatshirt)\b/,
    { neckline: 'crew', sleeveShape: 'bishop', cuffs: true },
    0
  ),
  preset(
    'blouse',
    'shirt',
    55,
    55,
    /\b(?:blouse a manches ballon|puff sleeve blouse)\b/,
    { sleeve: 0.38, sleeveShape: 'bishop', cuffs: true },
    0
  ),
  preset(
    'poet',
    'shirt',
    88,
    78,
    /\b(?:chemise de poete|poet shirt)\b/,
    { neckline: 'slit', sleeveShape: 'bishop', cuffs: true, hem: 'curved' },
    0
  ),
  preset(
    'oxford',
    'shirt',
    90,
    32,
    /\b(?:chemise oxford|oxford shirt)\b/,
    { collar: true, cuffs: true, hem: 'curved' },
    0
  ),
  preset(
    'camp',
    'shirt',
    74,
    60,
    /\b(?:chemisette|camp shirt)\b/,
    { sleeve: 0.38, collar: true },
    0
  ),
  preset(
    'cardigan',
    'shirt',
    84,
    62,
    /\b(?:cardigan)\b/,
    { neckline: 'v', open: true, cuffs: true },
    0
  ),
  preset('bolero', 'shirt', 0, 28, /\b(?:bolero)\b/, { open: true, hem: 'crop', sleeve: 0.66 }, 0),
  preset(
    'bell',
    'shirt',
    58,
    38,
    /\b(?:blouse a manches cloche|bell sleeve blouse)\b/,
    { sleeveShape: 'bell', neckline: 'boat' },
    0
  ),
  preset(
    'sheath',
    'dress',
    42,
    5,
    /\b(?:robe fourreau|sheath dress)\b/,
    { sleeve: 0.0, neckline: 'boat' },
    0
  ),
  preset(
    'shirtDress',
    'dress',
    53,
    36,
    /\b(?:robe chemise|shirt dress)\b/,
    { collar: true, belt: true, cuffs: true },
    0
  ),
  preset(
    'skater',
    'dress',
    28,
    98,
    /\b(?:robe patineuse|skater dress)\b/,
    { sleeve: 0.18, skirtShape: 'circle' },
    0
  ),
  preset(
    'gown',
    'dress',
    100,
    100,
    /\b(?:robe sirene|mermaid gown)\b/,
    { sleeve: 0.0, neckline: 'v', skirtShape: 'trumpet' },
    0
  ),
  preset(
    'kaftan',
    'dress',
    95,
    84,
    /\b(?:caftan|kaftan)\b/,
    { sleeve: 0.7, sleeveShape: 'bell', neckline: 'slit' },
    0
  ),
  preset(
    'tea',
    'dress',
    68,
    48,
    /\b(?:robe midi plissee|pleated midi dress)\b/,
    { sleeve: 0.32, belt: true, neckline: 'v' },
    18
  ),
  preset(
    'overcoat',
    'coat',
    66,
    28,
    /\b(?:pardessus|overcoat)\b/,
    { collar: true, cuffs: true },
    0
  ),
  preset(
    'duster',
    'coat',
    94,
    74,
    /\b(?:cache[ -]?poussiere|duster coat)\b/,
    { collar: true, skirtShape: 'aline' },
    0
  ),
  preset(
    'boiler',
    'suit',
    98,
    52,
    /\b(?:combinaison de travail|boiler suit)\b/,
    { collar: true, cuffs: true, belt: true, legShape: 'straight' },
    0
  ),
  preset('capri', 'pants', 64, 20, /\b(?:pantacourt|capri pants)\b/, { cuffs: true }, 0),
  preset(
    'bootcut',
    'pants',
    100,
    26,
    /\b(?:jean bootcut|bootcut jeans)\b/,
    { legShape: 'bootcut', belt: true },
    0
  ),
  preset(
    'flares',
    'pants',
    100,
    40,
    /\b(?:pantalon pattes d['’]elephant|bell bottoms)\b/,
    { legShape: 'flare' },
    0
  ),
  preset(
    'palazzo',
    'pants',
    98,
    90,
    /\b(?:palazzo(?: pants)?)\b/,
    { legShape: 'wide', belt: true },
    0
  ),
  preset(
    'aline',
    'lower',
    98,
    67,
    /\b(?:jupe trapeze|a[ -]?line skirt)\b/,
    { skirtShape: 'aline' },
    0
  ),
  preset('maxi', 'lower', 98, 72, /\b(?:jupe longue|maxi skirt)\b/, { skirtShape: 'maxi' }, 0),
  preset(
    'tennis',
    'lower',
    26,
    55,
    /\b(?:jupe de tennis|tennis skirt)\b/,
    { skirtShape: 'circle' },
    20
  ),
  preset('bandeau', 'upper', 15, 0, /\b(?:bandeau|bustier)\b/, {}, 0, false),
  preset(
    'cami',
    'upper',
    75,
    0,
    /\b(?:caraco|camisole|haut a bretelles?|strapp(?:ed|y) top)\b/,
    {},
    0,
    true
  ),
  preset('tank', 'shirt', 60, 15, /\b(?:debardeur|tank top)\b/, { sleeve: 0 }),
  preset('tee', 'shirt', 55, 40, /\b(?:t[ -]?shirt)\b/, { sleeve: 0.28 }),
  preset('polo', 'shirt', 65, 35, /\b(?:polo)\b/, { sleeve: 0.32, collar: true, cuffs: true }),
  preset('vest', 'shirt', 45, 30, /\b(?:gilet|waistcoat|vest)\b/, { sleeve: 0, open: true }),
  preset('hoodie', 'shirt', 80, 85, /\b(?:hoodie|sweat(?:shirt)? a capuche)\b/, {
    hood: true,
    cuffs: true
  }),
  preset('tunic', 'shirt', 100, 65, /\b(?:tunique|tunic)\b/, { sleeve: 0.6, belt: true }),
  preset('trench', 'coat', 75, 40, /\b(?:trench(?:-coat)?)\b/, {
    collar: true,
    belt: true,
    cuffs: true
  }),
  preset('sundress', 'dress', 55, 75, /\b(?:robe d['’ ]ete|sundress)\b/, { sleeve: 0 }),
  preset('romper', 'suit', 20, 40, /\b(?:combishort|romper)\b/, { sleeve: 0.2, belt: true }),
  preset('bermuda', 'pants', 40, 55, /\b(?:bermudas?)\b/, { belt: true }),
  preset('shorts', 'pants', 18, 45, /\b(?:shorts|short(?= (?:en|de|a|avec) |$))\b/, {
    cuffs: true
  }),
  preset('leggings', 'pants', 100, 0, /\b(?:leggings?)\b/, {}),
  preset('pencil', 'lower', 90, 0, /\b(?:jupe (?:droite|crayon)|(?:straight|pencil) skirt)\b/, {}),
  preset('pleated', 'lower', 55, 50, /\b(?:jupe .*plissee|pleated skirt)\b/, {}, 12),
  preset('mini', 'lower', 10, 85, /\b(?:mini[ -]?(?:jupe|skirt))\b/, {}),
  preset('capelet', 'back', 10, 30, /\b(?:capelette|capelet|cape courte)\b/, {}),
  preset('cloak', 'back', 90, 85, /\b(?:cape a capuche|hooded (?:cape|cloak))\b/, { hood: true }),
  preset('brim', 'hat', 65, 100, /\b(?:capeline|wide[ -]brimmed hat)\b/, {}),
  preset('cap', 'head', 0, 0, /\b(?:calotte|skullcap)\b/, {})
];

export function applyPreset(item: (typeof presets)[number]) {
  const { base, details, length, fullness, pleats, straps } = item;
  return {
    design: { ...designFor(base), ...details },
    length,
    fullness,
    pleats,
    straps,
    slot: coverage[base][0]!
  };
}

export function suggest(words: string, slot: GarmentSlot) {
  const text = words
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');
  const cut = text.replace(/\b(short|long)[ -]sleeved?\b|\bmanches? (courtes?|longues?)\b/g, '');
  const matches: [RegExp, Base][] = [
    [/combinaison|jumpsuit|overall|salopette/, 'suit'],
    [/manteau|veste|jacket|coat|blazer/, 'coat'],
    [/robe|dress/, 'dress'],
    [/jupe|skirt/, 'lower'],
    [/pantalon|jean|\bshorts\b|\bshort(?= (en|de|a|avec) |$)|trousers|pants|legging/, 'pants'],
    [/chemise|shirt|sweat|pull|blouse|tunique|hoodie/, 'shirt'],
    [/cape|cloak/, 'back'],
    [/\b(chapeau|casquette|bonnet|hat|cap|beanie)\b/, 'hat'],
    [/capuche|hood/, 'head'],
    [/debardeur|bustier|tank top/, 'upper']
  ];
  const item = presets.find((p) => p.match.test(cut));
  // A preset name can contain a length or collar word of its own.
  if (item && item.match.exec(text)?.[0] === text) return applyPreset(item);
  const proposal = item && applyPreset(item);
  const design = proposal?.design ?? designFor(matches.find(([re]) => re.test(cut))?.[1] ?? slot);
  design.hood =
    patternZones(slot, design).includes('upper') &&
    (design.hood || /capuche|hood/.test(text)) &&
    !/sans capuche|without (a )?hood/.test(text);
  if (/sans manches|sleeveless/.test(text)) design.sleeve = 0;
  else if (/manches? courtes?|short.sleeve/.test(text)) design.sleeve = 0.28;
  else if (/manches? longues?|long.sleeve/.test(text)) design.sleeve = 0.96;
  if (!design.neckline && /\bcol v\b|v[ -]neck/.test(text)) design.neckline = 'v';
  design.collar ||= /\bcol(?! v\b)\b|collar/.test(text);
  design.cuffs ||= /poignets|revers|cuffs/.test(text);
  design.belt ||= /ceinture|belt/.test(text);
  if (/ouvert|open.front/.test(text)) design.open = true;
  const length =
    item?.key === 'bermuda' || item?.key === 'capelet'
      ? item.length
      : /\bshorts?\b|\bcourte?s?\b/.test(cut)
        ? 18
        : /long|mi-mollet|calf|pantalon|trousers|jeans/.test(cut)
          ? 96
          : (proposal?.length ?? 50);
  return {
    pleats: proposal?.pleats ?? (/pliss|pleat/.test(text) ? 12 : 0),
    straps: !/sans bretelles?|strapless/.test(text) && (proposal?.straps ?? true),
    design,
    length,
    fullness: /ample|large|loose|wide(?![ -]brim)/.test(text) ? 80 : (proposal?.fullness ?? 50),
    slot: patternZones(slot, design)[0]!
  };
}

export function readDesign(raw: string): Design {
  const data = JSON.parse(raw);
  if (data.version !== 1 || !bases.includes(data.base)) throw Error();
  for (const key of cutKeys) {
    if (key in data && !(shapes[key] as readonly string[]).includes(data[key])) throw Error();
  }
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
