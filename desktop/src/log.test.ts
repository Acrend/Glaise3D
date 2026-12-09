import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { errorIn, lastError, openLog, sizeOf } from './log.js';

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

test('the error a program ended on is its last line that starts with "Error:"', () => {
  const said =
    '2026-12-09T01:00:00Z  INFO glaise is starting\n' +
    'Error: another Glaise3D is already running on the library /home/ada/lib\n' +
    '\nCaused by:\n    the lock is held\n';
  assert.equal(errorIn(said), 'another Glaise3D is already running on the library /home/ada/lib');
  assert.equal(errorIn('2026-12-09T01:00:00Z  INFO shutting down\n'), undefined);
  assert.equal(errorIn(''), undefined);
});

test('only what was written since the start is read, and a missing log says nothing', () => {
  const file = join(mkdtempSync(join(tmpdir(), 'glaise-')), 'glaise.log');
  assert.equal(sizeOf(file), 0);
  assert.equal(lastError(file, 0), undefined);
  writeFileSync(file, 'Error: the error of an earlier start\n');
  const from = sizeOf(file);
  assert.equal(lastError(file, from), undefined);
  writeFileSync(file, 'INFO started again\nError: the error of this start\n', { flag: 'a' });
  assert.equal(lastError(file, from), 'the error of this start');
  assert.equal(lastError(file, 0), 'the error of this start');
});
