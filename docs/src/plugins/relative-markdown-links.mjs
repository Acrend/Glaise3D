// Turns links between Markdown files into links between pages of the site.
//
// The documentation is written so that it also reads well on GitHub: a page links to another
// through the relative path of its file, for example [roadmap](../guide/roadmap.md#milestones).
// On the site that file is the page <base>/guide/roadmap/. This plugin converts such links at
// build time, and stops the build when a link points to a file that does not exist.
//
// It relies on a convention: file names are lower-case words separated by hyphens, so that a
// page's address is its file path without the extension.
import { existsSync } from 'node:fs';
import { relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const markdownExtension = /\.mdx?$/;
// A scheme (https:, mailto:), an absolute path or a bare fragment: not a link to a file.
const notRelative = /^([a-z][a-z0-9+.-]*:|\/|#)/i;

/**
 * @param {{ contentDir: string, base: string, locales?: string[] }} options
 *   contentDir: absolute path of the documentation content (docs/src/content/docs);
 *   base: the path the site is served from, such as /Glaise3D;
 *   locales: directories of contentDir that hold translations, such as ['fr'].
 * @returns a Markdown-tree plugin for Astro's Markdown processor (Sätteri).
 */
export function relativeMarkdownLinks({ contentDir, base, locales = [] }) {
  const sitePrefix = `${base.replace(/\/$/, '')}/`;

  /** 'fr/guide/roadmap.md' → 'fr/guide/roadmap'; 'decisions/index.md' → 'decisions' */
  const pageOf = (file) =>
    relative(contentDir, file)
      .split(sep)
      .join('/')
      .replace(markdownExtension, '')
      .replace(/(^|\/)index$/, '');
  const localeOf = (page) => locales.find((locale) => page === locale || page.startsWith(`${locale}/`));

  function rewrite(node, context) {
    if (!context.fileURL || !node.url || notRelative.test(node.url)) return;

    const [path, fragment] = node.url.split('#', 2);
    if (!markdownExtension.test(path)) return;

    const sourceFile = fileURLToPath(context.fileURL);
    const targetFile = fileURLToPath(new URL(path, context.fileURL));
    if (!existsSync(targetFile)) {
      throw new Error(`Broken link in ${sourceFile}: "${node.url}" points to a file that does not exist.`);
    }
    if (relative(contentDir, targetFile).startsWith('..')) return; // outside the documentation

    let page = pageOf(targetFile);
    // A translated page that links to a page without a translation keeps its reader in the same
    // language: the site serves every untranslated page under each locale, with a notice.
    const sourceLocale = localeOf(pageOf(sourceFile));
    if (sourceLocale && !localeOf(page)) page = page ? `${sourceLocale}/${page}` : sourceLocale;

    const address = sitePrefix + (page ? `${page}/` : '') + (fragment ? `#${fragment}` : '');
    context.setProperty(node, 'url', address);
  }

  return { name: 'glaise3d-relative-markdown-links', link: rewrite, definition: rewrite };
}
