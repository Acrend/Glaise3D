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

type Theme = (typeof THEMES)[number][0];

const root = document.documentElement;
const initial = THEMES.find(([id]) => id === root.dataset.theme)?.[0] ?? 'atelier';
let current = $state<Theme>(initial);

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
    try {
      localStorage.setItem('glaise3d.theme', next);
    } catch {
      // The palette still applies when storage is disabled.
    }
  }
};
