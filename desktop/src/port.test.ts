import assert from 'node:assert/strict';
import { createServer } from 'node:net';
import { test } from 'node:test';
import { ANY_PORT, choosePort, FIRST_PORT, portIsFree } from './port.js';

const freeExcept =
  (...taken: number[]) =>
  async (port: number) =>
    !taken.includes(port);

test('the first start asks for 7900', async () => {
  assert.equal(await choosePort(undefined, freeExcept()), FIRST_PORT);
});

test('a taken port gives the next free one', async () => {
  assert.equal(await choosePort(undefined, freeExcept(7900, 7901)), 7902);
});

test('the remembered port comes first, so that the interface keeps its settings', async () => {
  assert.equal(await choosePort(7903, freeExcept()), 7903);
  assert.equal(await choosePort(7903, freeExcept(7903)), FIRST_PORT);
});

test('when every port tried is taken the system chooses', async () => {
  assert.equal(await choosePort(undefined, async () => false), ANY_PORT);
});

test('a port something listens on is not free, and is free again afterwards', async () => {
  const server = createServer();
  await new Promise<void>((resolve) => server.listen({ host: '127.0.0.1', port: 0 }, resolve));
  const { port } = server.address() as { port: number };
  assert.equal(await portIsFree(port), false);
  await new Promise((resolve) => server.close(resolve));
  assert.equal(await portIsFree(port), true);
});
