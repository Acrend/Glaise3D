// The custom palette: five colours and a base, everything else derived by pure functions so that
// the same input always gives the same theme, and so that a palette can be shared as short text.

export type PaletteBase = 'dark' | 'light';

export interface CustomPalette {
  base: PaletteBase;
  bg: string;
  surface: string;
  text: string;
  accent: string;
  info: string;
}

export const DEFAULT_CUSTOM: CustomPalette = {
  base: 'dark',
  bg: '#141210',
  surface: '#1c1917',
  text: '#f3ede6',
  accent: '#e0703a',
  info: '#6fb3d9'
};

export const MIN_CONTRAST = 4.5;

const HEX = /^#[0-9a-f]{6}$/i;

type Rgb = readonly [number, number, number];

function toRgb(hex: string): Rgb {
  const channel = (i: number) => parseInt(hex.slice(i, i + 2), 16);
  return [channel(1), channel(3), channel(5)];
}

function toHex([r, g, b]: Rgb): string {
  return (
    '#' +
    [r, g, b]
      .map((v) =>
        Math.max(0, Math.min(255, Math.round(v)))
          .toString(16)
          .padStart(2, '0')
      )
      .join('')
  );
}

/** Mix two colours: `amount` is the share of `b` (0 gives `a`, 1 gives `b`). */
export function mix(a: string, b: string, amount: number): string {
  const x = toRgb(a);
  const y = toRgb(b);
  const part = (from: number, to: number) => from * (1 - amount) + to * amount;
  return toHex([part(x[0], y[0]), part(x[1], y[1]), part(x[2], y[2])]);
}

function luminance(hex: string): number {
  const channel = (v: number) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  const [r, g, b] = toRgb(hex);
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

/** WCAG contrast ratio between two colours, from 1 to 21. */
export function contrast(a: string, b: string): number {
  const x = luminance(a);
  const y = luminance(b);
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

/** Move `fg` towards white or black (whichever reads better on `bg`) until it reaches `min`. */
export function nudge(fg: string, bg: string, min = MIN_CONTRAST): string {
  if (contrast(fg, bg) >= min) return fg;
  const target = contrast('#ffffff', bg) >= contrast('#000000', bg) ? '#ffffff' : '#000000';
  for (let step = 1; step <= 20; step++) {
    const next = mix(fg, target, step / 20);
    if (contrast(next, bg) >= min) return next;
  }
  return target;
}

/** Black or white, whichever is the more readable on top of `bg`. */
function inkOn(bg: string): string {
  return contrast('#101010', bg) >= contrast('#ffffff', bg) ? '#101010' : '#ffffff';
}

function rgba(hex: string, alpha: number): string {
  const [r, g, b] = toRgb(hex);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

export function isHex(value: unknown): value is string {
  return typeof value === 'string' && HEX.test(value);
}

/** Every token of a palette, from the five colours and the base. Keys are CSS variable names. */
export function deriveTokens(palette: CustomPalette): Record<string, string> {
  const dark = palette.base === 'dark';
  const bg = palette.bg.toLowerCase();
  const surface = palette.surface.toLowerCase();
  const text = nudge(palette.text.toLowerCase(), surface);
  const accent = nudge(palette.accent.toLowerCase(), bg, 3);
  const info = nudge(palette.info.toLowerCase(), surface, 3);
  const ok = nudge(dark ? '#8fbf7a' : '#2f8a4e', surface, 3);
  const danger = nudge(dark ? '#e5645a' : '#c93a32', surface, 3);
  const rig = nudge(dark ? '#c08cf0' : '#8a3fc7', surface, 3);

  // Muted text must stay readable on the surface; the faint one is only for decoration.
  const muted = nudge(mix(text, surface, 0.3), surface);
  const faint = mix(text, surface, 0.52);
  const edge = dark ? '#000000' : text;

  return {
    '--bg': bg,
    '--surface': surface,
    '--surface-2': mix(surface, text, dark ? 0.05 : 0.035),
    '--surface-3': mix(surface, text, dark ? 0.11 : 0.08),
    '--line': mix(bg, text, dark ? 0.14 : 0.13),
    '--line-strong': mix(bg, text, dark ? 0.28 : 0.26),
    '--text': text,
    '--muted': muted,
    '--faint': faint,
    '--accent': accent,
    '--accent-hover': dark ? mix(accent, '#ffffff', 0.18) : mix(accent, '#000000', 0.15),
    '--accent-ink': inkOn(accent),
    '--accent-soft': rgba(accent, dark ? 0.14 : 0.1),
    '--info': info,
    '--ok': ok,
    '--danger': danger,
    '--c-image': info,
    '--c-rig': rig,
    '--stage-a': dark ? mix(surface, text, 0.1) : surface,
    '--stage-b': dark ? mix(bg, '#000000', 0.4) : mix(bg, '#000000', 0.07),
    '--grid': mix(bg, text, 0.5),
    '--wire': edge,
    '--clay': mix(bg, text, dark ? 0.62 : 0.22),
    '--shadow': dark ? '0 18px 50px rgba(0, 0, 0, 0.5)' : '0 18px 50px rgba(40, 40, 60, 0.16)'
  };
}

/** The palette as a short JSON text, for sharing. */
export function exportPalette(palette: CustomPalette): string {
  return JSON.stringify(palette);
}

/** Read a shared palette back; anything that is not a complete, valid palette gives null. */
export function importPalette(text: string): CustomPalette | null {
  try {
    const data: unknown = JSON.parse(text);
    if (typeof data !== 'object' || data === null) return null;
    const { base, bg, surface, text: ink, accent, info } = data as Record<string, unknown>;
    if (base !== 'dark' && base !== 'light') return null;
    if (!isHex(bg) || !isHex(surface) || !isHex(ink) || !isHex(accent) || !isHex(info)) return null;
    return { base, bg, surface, text: ink, accent, info };
  } catch {
    return null;
  }
}
