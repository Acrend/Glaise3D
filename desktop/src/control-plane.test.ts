import assert from 'node:assert/strict';
import { test } from 'node:test';
import { parseReady } from './control-plane.js';

test('the address is read from the ready file of the process started', () => {
  assert.equal(parseReady('{"listen":"127.0.0.1:7900","pid":4242}\n', 4242), '127.0.0.1:7900');
});

test('a file written by another process is not believed', () => {
  assert.equal(parseReady('{"listen":"127.0.0.1:7900","pid":4242}', 4243), undefined);
});

test('an address that is not the loopback one asked for is refused', () => {
  for (const listen of ['0.0.0.0:7900', '192.168.1.4:7900', 'example.org:80', '127.0.0.1:7900/x']) {
    assert.equal(parseReady(JSON.stringify({ listen, pid: 1 }), 1), undefined, listen);
  }
});

test('half a file, or something else than the expected line, is nothing', () => {
  for (const text of [
    '',
    '{"listen":"127.0.0.1:79',
    'null',
    '{"pid":1}',
    '{"listen":7900,"pid":1}'
  ]) {
    assert.equal(parseReady(text, 1), undefined, text);
  }
});
