import assert from 'node:assert/strict';
import { test } from 'node:test';
import { actionOf, zoomAfter, type Key } from './shortcuts.js';

const key = (name: string, held: Partial<Key> = {}): Key => ({
  key: name,
  control: false,
  alt: false,
  shift: false,
  ...held
});

test('the shortcuts of a browser that make sense in the window', () => {
  assert.equal(actionOf(key('F5')), 'reload');
  assert.equal(actionOf(key('r', { control: true })), 'reload');
  assert.equal(actionOf(key('F11')), 'full-screen');
  assert.equal(actionOf(key('q', { control: true })), 'quit');
  assert.equal(actionOf(key('=', { control: true })), 'zoom-in');
  assert.equal(actionOf(key('+', { control: true, shift: true })), 'zoom-in');
  assert.equal(actionOf(key('-', { control: true })), 'zoom-out');
  assert.equal(actionOf(key('0', { control: true })), 'zoom-reset');
});

test('a plain key, or one held with alt, is left to the interface', () => {
  assert.equal(actionOf(key('r')), undefined);
  assert.equal(actionOf(key('q')), undefined);
  assert.equal(actionOf(key('r', { control: true, alt: true })), undefined);
  assert.equal(actionOf(key('c', { control: true })), undefined);
});

test('the zoom moves by half a level and stays within its limits', () => {
  assert.equal(zoomAfter(0, 'zoom-in'), 0.5);
  assert.equal(zoomAfter(0, 'zoom-out'), -0.5);
  assert.equal(zoomAfter(9, 'zoom-in'), 9);
  assert.equal(zoomAfter(-7.5, 'zoom-out'), -7.5);
});
