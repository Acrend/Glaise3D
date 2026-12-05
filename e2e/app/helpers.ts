// What the tests of the application share: screenshots as visual evidence, and two checks that
// every screen must pass.
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { deflateSync } from 'node:zlib';
import { expect, type Locator, type Page, type TestInfo } from '@playwright/test';

export const shotsDir = fileURLToPath(new URL('../../data/shots/app/', import.meta.url));

/** How much of a page a screenshot keeps, from its top, in CSS pixels. */
const SHOT_HEIGHT = 2400;

/** Saves a named screenshot in data/shots/app/<project>/. CI uploads them with every run. */
export async function screenshot(page: Page, testInfo: TestInfo, name: string) {
  const directory = join(shotsDir, testInfo.project.name);
  mkdirSync(directory, { recursive: true });
  // The history grows with every test run on the same data: keep the top of the page, where
  // the tests look, so that a screenshot stays readable.
  const { width } = page.viewportSize()!;
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  await page.screenshot({
    path: join(directory, `${name}.png`),
    fullPage: true,
    clip: { x: 0, y: 0, width, height: Math.min(height, SHOT_HEIGHT) },
  });
}

/** Saves a screenshot of one part of the page, for what sits too low for `screenshot`. */
export async function screenshotOf(part: Locator, testInfo: TestInfo, name: string) {
  const directory = join(shotsDir, testInfo.project.name);
  mkdirSync(directory, { recursive: true });
  await part.screenshot({ path: join(directory, `${name}.png`) });
}

/** Collects what the page logs as an error or throws; a test ends by expecting none. */
export function watchForErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text());
  });
  page.on('pageerror', (error) => errors.push(String(error)));
  return errors;
}

export async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, 'the page must not scroll sideways').toBeLessThanOrEqual(0);
}

/** CRC-32 of a PNG chunk, written out so that the test needs no library. */
function crc32(bytes: Buffer): number {
  let crc = 0xffffffff;
  for (const byte of bytes) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit++) crc = crc & 1 ? (crc >>> 1) ^ 0xedb88320 : crc >>> 1;
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function chunk(type: string, data: Buffer): Buffer {
  const body = Buffer.concat([Buffer.from(type, 'ascii'), data]);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(data.length);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([length, body, crc]);
}

/** A real, tiny PNG: a size × size square of one orange colour. */
export function orangePng(size = 16): Buffer {
  const header = Buffer.alloc(13);
  header.writeUInt32BE(size, 0);
  header.writeUInt32BE(size, 4);
  header.set([8, 2, 0, 0, 0], 8); // 8 bits, RGB, default compression, filter and interlace
  const row = Buffer.concat([Buffer.from([0]), Buffer.from(Array(size).fill([224, 112, 58]).flat())]);
  const pixels = deflateSync(Buffer.concat(Array(size).fill(row)));
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', header),
    chunk('IDAT', pixels),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}
