export const FRAMINGS = ['auto', 'object', 'character', 'creature', 'none'] as const;
export type Framing = (typeof FRAMINGS)[number];
export const FORMATS = ['auto', 'square', 'portrait', 'landscape'] as const;
export type PictureFormat = (typeof FORMATS)[number];
export const DEFINITIONS = ['standard', 'high'] as const;
export type Definition = (typeof DEFINITIONS)[number];

export interface FramingSettings {
  framing: Framing;
  format: PictureFormat;
  definition: Definition;
}

const CHARACTER_WORDS =
  'character|personnage|humano[iï]de?|human|humaine?|wom[ae]n|m[ae]n|girl|boy|femme|homme|fille|gar[cç]on|lady|guy|witch|sorci[eè]re?|wizard|mage|magicien(ne)?|sorcerer|sorceress|knight|chevali[eè]re?|warrior|guerri[eè]re?|soldier|soldat|paladin|archer|assassin|ninja|samura[iï]|samoura[iï]|viking|hero|heroine|h[eé]ros|h[eé]ro[iï]ne|princess|princesse|prince|king|queen|roi|reine|elf|elfe|orc|orque|dwarf|nain|goblin|gobelin|demon|d[eé]mon|angel|ange|vampire|zombie|cyborg|android|andro[iï]de|astronaut|astronaute|monk|moine|priest|pr[eê]tre|druid|druide|barbarian|barbare|avatar|a[- ]pose|t[- ]pose';
const CREATURE_WORDS =
  'creature|cr[eé]ature|quadruped|quadrup[eè]de|four legs|quatre pattes|wolf|loup|fox|renard|kitsune|cat|chat|dog|chien|dragon|horse|cheval|lion|tiger|tigre|bear|ours|deer|cerf|boar|sanglier|lizard|l[eé]zard|chimera|chim[eè]re|griffin|griffon|beast|b[eê]te|panther|panth[eè]re|rat|mouse|souris|rabbit|lapin';
const HELD_WORDS =
  'holding|wielding|carrying|sword|shield|axe|staff|spear|bow|dagger|hammer|mace|wand|lantern|torch|gun|rifle|épée|bouclier|hache|bâton|lance|arc';
const EMPTY_HANDS =
  'unarmed|no weapons?|nothing in (his|her|its|their) hands|empty hands|mains vides|sans arme';

const WORD = '[\\p{L}\\p{N}_]';
const whole = (words: string, prefix = '', suffix = '') =>
  new RegExp(`(?<!${WORD})${prefix}(?:${words})${suffix}(?!${WORD})`, 'iu');
const character = whole(CHARACTER_WORDS, `(?<!(?<!${WORD})(?:de |d'|of ))`, 's?');
const creature = whole(CREATURE_WORDS, '', 's?');
const held = whole(HELD_WORDS);
const emptyHands = whole(EMPTY_HANDS);

export function resolveFraming(prompt: string, framing: Framing): Exclude<Framing, 'auto'> {
  if (framing !== 'auto') return framing;
  if (character.test(prompt)) return 'character';
  return creature.test(prompt) ? 'creature' : 'object';
}

export function heldObject(prompt: string, framing: Framing): string | undefined {
  if (resolveFraming(prompt, framing) !== 'character' || emptyHands.test(prompt)) return;
  return held.exec(prompt)?.[0];
}

const DIMENSIONS = {
  square: { standard: [1024, 1024], high: [1536, 1536] },
  portrait: { standard: [832, 1248], high: [1024, 1536] },
  landscape: { standard: [1216, 832], high: [1536, 1024] }
} as const;

export function pictureParams(prompt: string, settings: FramingSettings) {
  const { framing, format, definition } = settings;
  // Let the worker choose its native dimensions for automatic standard output.
  if (format === 'auto' && definition === 'standard') return { framing };
  const effective =
    format === 'auto'
      ? resolveFraming(prompt, framing) === 'character'
        ? 'portrait'
        : 'square'
      : format;
  const [width, height] = DIMENSIONS[effective][definition];
  return { framing, width, height };
}

export function framingSettingsOf(params: Record<string, unknown> = {}): FramingSettings {
  const framing = FRAMINGS.find((item) => item === params.framing) ?? 'auto';
  const formats = ['square', 'portrait', 'landscape'] as const;
  for (const format of formats) {
    for (const definition of DEFINITIONS) {
      const [width, height] = DIMENSIONS[format][definition];
      if (width === params.width && height === params.height)
        return { framing, format, definition };
    }
  }
  if (params.width === 832 && params.height === 1216) {
    return { framing, format: 'portrait', definition: 'standard' };
  }
  return { framing, format: 'auto', definition: 'standard' };
}
