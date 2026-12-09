import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { openLog } from './log.js';

test('each message is a line with its time, in a folder made for it', () => {
  const file = join(mkdtempSync(join(tmpdir(), 'glaise-')), 'logs', 'window.log');
  const log = openLog(file);
  log('first');
  log('second');
  assert.match(readFileSync(file, 'utf8'), /^\S+Z first\n\S+Z second\n$/);
});

test('a log that cannot be written stops nothing', () => {
  const folder = mkdtempSync(join(tmpdir(), 'glaise-'));
  writeFileSync(join(folder, 'logs'), 'a file where the folder should be');
  const log = openLog(join(folder, 'logs', 'window.log'));
  assert.doesNotThrow(() => log('lost'));
});
