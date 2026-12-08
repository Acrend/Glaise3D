import assert from 'node:assert/strict';
import { test } from 'node:test';
import { errorPage } from './error-page.js';

test('the page names the log and carries the two requests', () => {
  const page = errorPage(
    'did-not-start',
    '/home/ada/.local/share/glaise3d-demo/logs/glaise.log',
    'en-GB'
  );
  assert.match(page, /Glaise3D could not start/);
  assert.match(page, /glaise3d-demo\/logs\/glaise\.log/);
  assert.ok(page.includes('href="https://window.glaise3d.invalid/try-again"'));
  assert.ok(page.includes('href="https://window.glaise3d.invalid/open-logs"'));
});

test('it is in French on a French system, in English on any other', () => {
  assert.match(errorPage('stopped', 'x', 'fr-CA'), /Glaise3D s’est arrêté/);
  assert.match(errorPage('stopped', 'x', 'de'), /Glaise3D has stopped/);
});

test('a path cannot write markup into the page', () => {
  const page = errorPage('stopped', 'C:\\Users\\<b>"x"&y\\glaise.log', 'en');
  assert.match(page, /C:\\Users\\&lt;b&gt;&quot;x&quot;&amp;y\\glaise\.log/);
  assert.doesNotMatch(page, /<b>/);
});
