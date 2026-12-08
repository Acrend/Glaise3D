// Documentation site: https://acrend.github.io/Glaise3D/
// Content lives in src/content/docs as plain Markdown, written so that it also reads well on GitHub:
// relative links between .md files and GitHub alerts (> [!NOTE]) are converted at build time.
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'astro/config';
import { satteri } from '@astrojs/markdown-satteri';
import starlight from '@astrojs/starlight';
import mermaid from 'astro-mermaid';
import starlightGitHubAlerts from 'starlight-github-alerts';
import { relativeMarkdownLinks } from './src/plugins/relative-markdown-links.mjs';

// The site is served from a sub-path on GitHub Pages. Both values can be overridden
// (for a custom domain or a preview deployment) without touching this file.
const site = process.env.DOCS_SITE || 'https://acrend.github.io';
const base = process.env.DOCS_BASE || '/Glaise3D';

const repository = 'https://github.com/Acrend/Glaise3D';
const contentDir = fileURLToPath(new URL('./src/content/docs/', import.meta.url));

export default defineConfig({
  site,
  base,
  trailingSlash: 'always',
  markdown: {
    // Sätteri is Astro's Markdown processor. The integrations below add their own plugins to it.
    processor: satteri({ mdastPlugins: [relativeMarkdownLinks({ contentDir, base, locales: ['fr'] })] }),
  },
  integrations: [
    // Must be listed before Starlight so that ```mermaid blocks are picked up first.
    mermaid({ autoTheme: true }),
    starlight({
      title: 'Glaise3D',
      description:
        'A local-first AI studio that turns text or an image into a textured, rigged and animated 3D model.',
      logo: { src: './src/assets/logo.svg', alt: '' },
      favicon: '/favicon.svg',
      defaultLocale: 'root',
      locales: {
        root: { label: 'English', lang: 'en' },
        fr: { label: 'Français', lang: 'fr' },
      },
      social: [{ icon: 'github', label: 'GitHub', href: repository }],
      editLink: { baseUrl: `${repository}/edit/main/docs/` },
      // The fonts of the landing page and of the studio, then the theme that uses them.
      customCss: [
        '@fontsource-variable/fraunces',
        '@fontsource-variable/jetbrains-mono',
        '@fontsource-variable/manrope',
        './src/styles/custom.css',
      ],
      plugins: [starlightGitHubAlerts()],
      sidebar: [
        {
          label: 'Guide',
          translations: { fr: 'Guide' },
          items: [
            { slug: 'guide/what-is-glaise3d' },
            { slug: 'guide/installing' },
            { slug: 'guide/using-the-studio' },
            { slug: 'guide/remote-access' },
            { slug: 'guide/upgrading' },
            { slug: 'guide/troubleshooting' },
            { slug: 'guide/hardware' },
            { slug: 'guide/roadmap' },
            { slug: 'guide/parity' },
          ],
        },
        {
          label: 'Architecture',
          translations: { fr: 'Architecture' },
          items: [
            { slug: 'architecture/overview' },
            { slug: 'architecture/protocol' },
            { slug: 'architecture/run-modes' },
            { slug: 'architecture/images-and-builds' },
            { slug: 'architecture/performance' },
            { slug: 'architecture/native-packages' },
          ],
        },
        {
          label: 'Decisions',
          translations: { fr: 'Décisions' },
          items: [{ autogenerate: { directory: 'decisions' } }],
        },
        {
          label: 'History',
          translations: { fr: 'Historique' },
          items: [{ autogenerate: { directory: 'history' } }],
        },
        {
          label: 'Contributing',
          translations: { fr: 'Contribuer' },
          items: [
            { slug: 'contributing/workflow' },
            { slug: 'contributing/ci-cd' },
            { slug: 'contributing/releases' },
            { slug: 'contributing/writing-a-worker' },
            { slug: 'contributing/trying-the-windows-installer' },
          ],
        },
      ],
    }),
  ],
});
