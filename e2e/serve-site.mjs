// Minimal static server for the built documentation site, used by the browser tests.
//
// It behaves like GitHub Pages: files are served under the repository's base path,
// a directory resolves to its index.html, and an unknown path answers 404 with 404.html.
// Usage: node serve-site.mjs [directory]   (defaults to ../docs/dist)
import { createServer } from 'node:http';
import { readFile, stat } from 'node:fs/promises';
import { extname, join, resolve, sep } from 'node:path';

const root = resolve(process.argv[2] ?? '../docs/dist');
const base = (process.env.DOCS_BASE || '/Glaise3D').replace(/\/$/, '');
const port = Number(process.env.SITE_PORT || 4173);

const contentTypes = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.xml': 'application/xml; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.webp': 'image/webp',
  '.avif': 'image/avif',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
  '.wasm': 'application/wasm',
  '.txt': 'text/plain; charset=utf-8',
};

/** Maps a request path to a file inside the site, or null when it is outside it. */
async function findFile(pathname) {
  if (pathname !== base && !pathname.startsWith(`${base}/`)) return null;
  const relative = decodeURIComponent(pathname.slice(base.length));
  const candidate = resolve(join(root, relative));
  if (candidate !== root && !candidate.startsWith(root + sep)) return null;
  try {
    const info = await stat(candidate);
    return info.isDirectory() ? join(candidate, 'index.html') : candidate;
  } catch {
    return null;
  }
}

async function send(response, status, file) {
  const body = await readFile(file);
  const type = contentTypes[extname(file)] ?? 'application/octet-stream';
  response.writeHead(status, { 'content-type': type, 'cache-control': 'no-store' });
  response.end(body);
}

const server = createServer(async (request, response) => {
  const { pathname } = new URL(request.url, 'http://localhost');
  try {
    const file = await findFile(pathname);
    if (file) return await send(response, 200, file);
    return await send(response, 404, join(root, '404.html'));
  } catch {
    response.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' });
    response.end('Not found');
  }
});

server.listen(port, '127.0.0.1', () => {
  console.log(`Serving ${root} on http://127.0.0.1:${port}${base}/`);
});
