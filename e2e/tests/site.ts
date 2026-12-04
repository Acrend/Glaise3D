// Helpers shared by the documentation-site tests: where the built site is, which pages it
// contains, and how a URL maps back to a file of the build.
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const distDir = fileURLToPath(new URL('../../docs/dist/', import.meta.url));
export const shotsDir = fileURLToPath(new URL('../../data/shots/site/', import.meta.url));
export const basePath = `${(process.env.DOCS_BASE || '/Glaise3D').replace(/\/$/, '')}/`;

/** Site-relative paths of every page of the build: '', 'guide/roadmap/', 'fr/', ... */
export function listPages(): string[] {
  if (!existsSync(join(distDir, 'index.html'))) {
    throw new Error(`No built site in ${distDir}. Run "task docs:build" first.`);
  }
  return readdirSync(distDir, { recursive: true, encoding: 'utf8' })
    .filter((file) => file === 'index.html' || file.endsWith('/index.html'))
    .map((file) => file.slice(0, -'index.html'.length))
    .sort();
}

/** The file of the build that answers a URL path, or null when the path leaves the site. */
export function fileForPath(pathname: string): string | null {
  if (!pathname.startsWith(basePath)) return null;
  const file = join(distDir, decodeURIComponent(pathname.slice(basePath.length)));
  if (!existsSync(file)) return null;
  return statSync(file).isDirectory() ? join(file, 'index.html') : file;
}

const anchorsByFile = new Map<string, Set<string>>();

/** Every id="..." of an HTML file: the fragments a link may point to. */
export function anchorsOf(file: string): Set<string> {
  let anchors = anchorsByFile.get(file);
  if (!anchors) {
    const html = readFileSync(file, 'utf8');
    anchors = new Set([...html.matchAll(/\sid="([^"]+)"/g)].map((match) => match[1]));
    anchorsByFile.set(file, anchors);
  }
  return anchors;
}
