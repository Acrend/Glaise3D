import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { parseRemembered, readRemembered, writeRemembered } from './remembered.js';

test('what is written is read back, in a folder that did not exist', () => {
  const file = join(mkdtempSync(join(tmpdir(), 'glaise-')), 'new', 'window.json');
  writeRemembered(file, { port: 7901 });
  assert.deepEqual(readRemembered(file), { port: 7901 });
});

test('a missing or damaged file remembers nothing', () => {
  const folder = mkdtempSync(join(tmpdir(), 'glaise-'));
  assert.deepEqual(readRemembered(join(folder, 'absent.json')), {});
  writeFileSync(join(folder, 'cut.json'), '{"port":79');
  assert.deepEqual(readRemembered(join(folder, 'cut.json')), {});
});

test('only a port a user program may listen on is kept', () => {
  assert.deepEqual(parseRemembered('{"port":7900}'), { port: 7900 });
  for (const text of [
    '{"port":80}',
    '{"port":70000}',
    '{"port":"7900"}',
    '{"port":7900.5}',
    'null',
    '[]'
  ]) {
    assert.deepEqual(parseRemembered(text), {}, text);
  }
});
