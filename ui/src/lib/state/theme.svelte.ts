import { paintTabIcon } from '../brand';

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
  ['cerise', 'Cerise']
] as const;

// The skin sets the shapes and the type of headings; the palette sets the colours. They are
// chosen apart and both are kept in the browser.
export const SKINS = ['atelier', 'planche', 'galet'] as const;

type Skin = (typeof SKINS)[number];
type Theme = (typeof THEMES)[number][0];

const root = document.documentElement;
const initial = THEMES.find(([id]) => id === root.dataset.theme)?.[0] ?? 'atelier';
let current = $state<Theme>(initial);
let currentSkin = $state<Skin>(SKINS.find((id) => id === root.dataset.skin) ?? 'atelier');

function remember(key: string, value: string) {
  try {
    localStorage.setItem(`glaise3d.${key}`, value);
  } catch {
    // The choice still applies when storage is disabled.
  }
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
    paintTabIcon();
    remember('theme', next);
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
