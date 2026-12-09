import assert from 'node:assert/strict';
import {
  appendFileSync,
  closeSync,
  fstatSync,
  mkdtempSync,
  openSync,
  readFileSync,
  renameSync,
  writeFileSync
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { errorIn, lastError, openLog } from './log.js';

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
    'Error: the first one\n' +
    'Error: another Glaise3D is already running on the library /home/ada/lib\r\n' +
    '\nCaused by:\n    the lock is held\n';
  assert.equal(errorIn(said), 'another Glaise3D is already running on the library /home/ada/lib');
  assert.equal(errorIn('2026-12-09T01:00:00Z  INFO shutting down\n'), undefined);
  assert.equal(errorIn('a line that says Error: in its middle\n'), undefined);
  assert.equal(errorIn(''), undefined);
});

test('a text clipped at its start has no first line', () => {
  // The cut fell just before these words, inside a longer line: they start no line.
  assert.equal(errorIn('Error: the end of a longer line\nINFO more\n', true), undefined);
  assert.equal(errorIn('Error: a line without its end', true), undefined);
  assert.equal(errorIn('the end of a line\nError: a whole line\n', true), 'a whole line');
});

test('only what the program wrote since it was started is read', () => {
  const file = join(mkdtempSync(join(tmpdir(), 'glaise-')), 'glaise.log');
  writeFileSync(file, 'Error: the error of an earlier start\n');
  const log = openSync(file, 'a+');
  const from = fstatSync(log).size;
  assert.equal(lastError(log, from), undefined);
  appendFileSync(log, 'INFO started again\nError: the error of this start\n');
  assert.equal(lastError(log, from), 'the error of this start');
  // The file the program writes to is the one read, whatever its path names by now.
  renameSync(file, `${file}.1`);
  writeFileSync(file, 'Error: the error of another program\n');
  assert.equal(lastError(log, from), 'the error of this start');
  closeSync(log);
  assert.equal(lastError(log, from), undefined);
});

test('of a long log only the end is read, from a whole line', () => {
  const file = join(mkdtempSync(join(tmpdir(), 'glaise-')), 'glaise.log');
  const log = openSync(file, 'a+');
  const read = 16 * 1024;

  // The cut, 16 KiB before the end, falls inside a line, just before words that look like an
  // error: they start no line.
  const looksLikeOne = 'Error: not the start of a line';
  const end = '\nINFO the last line\n';
  const rest = 'y'.repeat(read - looksLikeOne.length - end.length);
  appendFileSync(log, `INFO ${'x'.repeat(100)}${looksLikeOne}${rest}${end}`);
  assert.equal(lastError(log, 0), undefined);

  // Here it falls in the middle of an "é" of two bytes, in a line that is given up anyway.
  const last = '\nError: the last one\n';
  assert.equal(Buffer.byteLength(last) % 2, 1);
  appendFileSync(log, 'é'.repeat(read / 2) + last);
  assert.equal(lastError(log, 0), 'the last one');
  closeSync(log);
});
