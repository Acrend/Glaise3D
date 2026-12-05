// Two more ways through the studio: bringing a picture instead of generating one, and exporting
// a finished 3D model again with another preset. Named screenshots go to data/shots/app/<project>/.
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { deflateSync } from 'node:zlib';
import { expect, test, type Page, type TestInfo } from '@playwright/test';

const shotsDir = fileURLToPath(new URL('../../data/shots/app/', import.meta.url));

async function screenshot(page: Page, testInfo: TestInfo, name: string) {
  const directory = join(shotsDir, testInfo.project.name);
  mkdirSync(directory, { recursive: true });
  // The history grows with every test run: keep the top of the page, where this test looks.
  const { width } = page.viewportSize()!;
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  await page.screenshot({
    path: join(directory, `${name}.png`),
    fullPage: true,
    clip: { x: 0, y: 0, width, height: Math.min(height, 2400) },
  });
}

async function expectNoHorizontalScroll(page: Page) {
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
function orangePng(size = 16): Buffer {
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

test('a picture brought by the user becomes a 3D model', async ({ page }, testInfo) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  const stage = page.getByRole('region', { name: 'Result' });
  const card = page.getByRole('region', { name: 'Identity card' });
  const history = page.getByRole('region', { name: 'History' });
  const fileName = `my-teapot-${testInfo.project.name}-${Date.now()}.png`;

  await page.goto('/');
  await expect(page.getByText('Or bring your own picture')).toBeVisible();
  await screenshot(page, testInfo, '08-import-1-panel');

  // A file that is not a picture is refused with the server's message.
  await page.getByLabel('Choose a picture').setInputFiles({
    name: 'notes.png',
    mimeType: 'image/png',
    buffer: Buffer.from('this is plain text, not a picture'),
  });
  await expect(page.getByRole('alert')).toContainText(/PNG|JPEG|WebP/);
  await screenshot(page, testInfo, '08-import-2-refused');

  // A real picture is shown as the result, with the form that makes a 3D model of it.
  await page.getByLabel('Choose a picture').setInputFiles({
    name: fileName,
    mimeType: 'image/png',
    buffer: orangePng(),
  });
  await expect(page.getByRole('alert')).toHaveCount(0);
  await expect(stage.getByRole('img', { name: `Imported picture: ${fileName}` })).toBeVisible();
  await expect(card.getByText('This picture was brought by you: no model made it.')).toBeVisible();
  await expect(history.getByRole('button', { name: new RegExp(`Imported picture ${fileName}`) })).toBeVisible();
  await screenshot(page, testInfo, '08-import-3-done');

  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible();
  await expect(
    history.getByRole('button', { name: new RegExp(`3D model From the picture "${fileName}"`) }),
  ).toBeVisible();
  await screenshot(page, testInfo, '08-import-4-model');

  await page.getByRole('button', { name: 'Français' }).click();
  await page
    .getByRole('region', { name: 'Historique' })
    .getByRole('button', { name: new RegExp(`Image importée ${fileName}`) })
    .click();
  await expect(
    page.getByRole('region', { name: 'Résultat' }).getByRole('img', { name: `Image importée : ${fileName}` }),
  ).toBeVisible();
  await expect(
    page.getByRole('region', { name: /Fiche d.identité/ }).getByText(/aucun modèle ne l.a créée/),
  ).toBeVisible();
  await screenshot(page, testInfo, '08-import-5-french');

  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});

test('a finished 3D model can be exported again with another preset', async ({ page }, testInfo) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  const stage = page.getByRole('region', { name: 'Result' });
  const history = page.getByRole('region', { name: 'History' });

  await page.goto('/');
  await page.getByLabel('Prompt').fill(`An export test teapot, ${testInfo.project.name} ${Date.now()}`);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible();

  const form = stage.getByRole('form', { name: 'Export again' });
  await expect(form).toBeVisible();
  await screenshot(page, testInfo, '09-export-1-offer');

  await form.getByLabel('Export').selectOption('game');
  await form.getByRole('button', { name: 'Export again' }).click();

  // The export is the selected job: a new model, with its facts, viewer and download.
  await expect(stage.getByText('3D model export')).toBeVisible();
  await expect(stage.getByText('3D model ready')).toBeVisible();
  await expect(stage.getByRole('region', { name: 'Model viewer' }).locator('canvas')).toBeVisible();
  await expect(stage.getByRole('link', { name: 'Download GLB' })).toBeVisible();
  const facts = stage.getByRole('heading', { name: 'Facts' }).locator('xpath=..');
  await expect(facts.getByText('Source generation')).toBeVisible();
  await expect(facts.getByText('game', { exact: true })).toBeVisible();
  await expect(history.getByRole('button', { name: /3D model export Exported again, game setting/ }).first()).toBeVisible();
  await screenshot(page, testInfo, '09-export-2-done');

  // An export can be exported again too.
  await expect(stage.getByRole('form', { name: 'Export again' })).toBeVisible();

  await page.getByRole('button', { name: 'Français' }).click();
  await expect(
    page.getByRole('region', { name: 'Résultat' }).getByRole('form', { name: 'Exporter à nouveau' }),
  ).toBeVisible();
  await expect(
    page
      .getByRole('region', { name: 'Historique' })
      .getByRole('button', { name: /Export du modèle 3D Exporté à nouveau, réglage jeu/ })
      .first(),
  ).toBeVisible();
  await screenshot(page, testInfo, '09-export-3-french');

  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});
