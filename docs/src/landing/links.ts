export type Language = 'en' | 'fr';

const base = import.meta.env.BASE_URL.replace(/\/$/, '');

export function siteLink(lang: Language, path = '') {
  return `${base}/${lang === 'fr' ? 'fr/' : ''}${path}`;
}

export const github = 'https://github.com/Acrend/Glaise3D';
export const guide = 'guide/what-is-glaise3d/';
