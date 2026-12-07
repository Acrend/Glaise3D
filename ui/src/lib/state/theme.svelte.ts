import { paintTabIcon } from '../brand';
import {
  DEFAULT_CUSTOM,
  deriveTokens,
  exportPalette,
  importPalette,
  type CustomPalette
} from '../theme/custom';

export const THEMES = [
  ['atelier', 'Atelier'],
  ['encre', 'Encre'],
  ['graphite', 'Graphite'],
  ['ocean', 'Ocean'],
  ['foret', 'Foret'],
  ['minuit', 'Minuit'],
  ['bordeaux', 'Bordeaux'],
  ['neon', 'Neon'],
  ['porcelaine', 'Porcelaine'],
  ['sable', 'Sable'],
  ['lavande', 'Lavande'],
  ['cerise', 'Cerise'],
  ['papier', 'Papier'],
  ['contraste', 'Contraste'],
  ['cuivre', 'Cuivre'],
  ['marine', 'Marine'],
  ['prune', 'Prune'],
  ['terracotta', 'Terracotta'],
  ['menthe', 'Menthe'],
  ['solaire', 'Solaire']
] as const;

// The custom palette is not in the list: its colours are the user's, derived into tokens that
// are set on the root element (and kept ready for the first paint, see static/theme.js).
export const CUSTOM = 'custom';

// The skin sets the shapes and the type of headings; the palette sets the colours. They are
// chosen apart and both are kept in the browser.
export const SKINS = ['atelier', 'planche', 'galet'] as const;

type Skin = (typeof SKINS)[number];
type Theme = (typeof THEMES)[number][0] | typeof CUSTOM;

const root = document.documentElement;

function readCustom(): CustomPalette {
  try {
    return importPalette(localStorage.getItem('glaise3d.custom') ?? '') ?? DEFAULT_CUSTOM;
  } catch {
    return DEFAULT_CUSTOM;
  }
}

const initial: Theme =
  root.dataset.theme === CUSTOM
    ? CUSTOM
    : (THEMES.find(([id]) => id === root.dataset.theme)?.[0] ?? 'atelier');
let current = $state<Theme>(initial);
let currentSkin = $state<Skin>(SKINS.find((id) => id === root.dataset.skin) ?? 'atelier');
let custom = $state<CustomPalette>(readCustom());
let appliedTokens: string[] = initial === CUSTOM ? Object.keys(deriveTokens(custom)) : [];

function remember(key: string, value: string) {
  try {
    localStorage.setItem(`glaise3d.${key}`, value);
  } catch {
    // The choice still applies when storage is disabled.
  }
}

// Set the derived tokens of the custom palette on the root element, or take them off again.
function paintCustom(active: boolean) {
  for (const name of appliedTokens) root.style.removeProperty(name);
  appliedTokens = [];
  root.style.removeProperty('color-scheme');
  if (!active) return;
  const tokens = { ...deriveTokens(custom), 'color-scheme': custom.base };
  for (const [name, value] of Object.entries(tokens)) root.style.setProperty(name, value);
  appliedTokens = Object.keys(tokens);
  remember('custom.tokens', JSON.stringify(tokens));
}

// The icon of the tab follows the palette from the first frame, once the styles apply.
requestAnimationFrame(() => paintTabIcon());

export const theme = {
  get current() {
    return current;
  },
  set(next: Theme) {
    current = next;
    root.dataset.theme = next;
    paintCustom(next === CUSTOM);
    paintTabIcon();
    remember('theme', next);
  },
  get custom() {
    return custom;
  },
  setCustom(next: CustomPalette) {
    custom = next;
    remember('custom', exportPalette(next));
    this.set(CUSTOM);
  },
  resetCustom() {
    this.setCustom(DEFAULT_CUSTOM);
  },
  get skin() {
    return currentSkin;
  },
  setSkin(next: Skin) {
    currentSkin = next;
    root.dataset.skin = next;
    remember('skin', next);
  }
};
