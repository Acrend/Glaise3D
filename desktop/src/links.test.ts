import assert from 'node:assert/strict';
import { test } from 'node:test';
import { mayOpenOutside, reachesInterface, shellRequest, staysInside } from './links.js';

const home = 'http://127.0.0.1:7900';

test('only the address of the control plane is inside', () => {
  assert.ok(staysInside('http://127.0.0.1:7900/library?kind=model#top', home));
  for (const outside of [
    'http://127.0.0.1:7901/',
    'http://localhost:7900/',
    'https://127.0.0.1:7900/',
    'http://127.0.0.1:7900.example.org/',
    'http://example.org/?next=http://127.0.0.1:7900/',
    'file:///etc/passwd',
    'not an address'
  ]) {
    assert.equal(staysInside(outside, home), false, outside);
  }
});

test('a request reaches the control plane or nothing', () => {
  assert.ok(reachesInterface('http://127.0.0.1:7900/api/v1/system', home));
  assert.ok(reachesInterface('ws://127.0.0.1:7900/api/v1/events', home));
  for (const outside of [
    'http://127.0.0.1:7901/api/v1/system',
    'https://127.0.0.1:7900/',
    'https://example.org/font.woff2',
    'wss://example.org/socket',
    'http://localhost:7900/'
  ]) {
    assert.equal(reachesInterface(outside, home), false, outside);
  }
});

test('only a web page goes to the browser of the system', () => {
  assert.ok(mayOpenOutside('https://huggingface.co/black-forest-labs'));
  assert.ok(mayOpenOutside('http://example.org'));
  for (const refused of ['file:///etc/passwd', 'javascript:alert(1)', 'smb://host/share', 'x']) {
    assert.equal(mayOpenOutside(refused), false, refused);
  }
});

test('the error page asks for two things and no other', () => {
  assert.equal(shellRequest('https://window.glaise3d.invalid/open-logs'), 'open-logs');
  assert.equal(shellRequest('https://window.glaise3d.invalid/try-again'), 'try-again');
  assert.equal(shellRequest('https://window.glaise3d.invalid/quit'), undefined);
  assert.equal(
    shellRequest('https://example.org/?next=https://window.glaise3d.invalid/try-again'),
    undefined
  );
});
