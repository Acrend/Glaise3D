// The 3D viewer of a finished model, in the browser: it must draw something, and each display
// mode must be reachable. WebGL runs on the software renderer of headless Chromium.
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import type { Locator, Page, TestInfo } from '@playwright/test';
import { expect, test } from './test';
import { openGenerate, screenshotCanvas, watchForPolicyViolations, makeModelFromStage } from './helpers';

const shotsDir = fileURLToPath(new URL('../../data/shots/app/', import.meta.url));

async function saveShot(shot: Buffer, testInfo: TestInfo, name: string) {
  const directory = join(shotsDir, testInfo.project.name);
  mkdirSync(directory, { recursive: true });
  writeFileSync(join(directory, `${name}.png`), shot);
}

/** How many different colours a PNG holds, counted in the page so that no image library is needed. */
async function distinctColours(page: Page, png: Buffer): Promise<number> {
  return page.evaluate(async (base64) => {
    const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
    const bitmap = await createImageBitmap(new Blob([bytes], { type: 'image/png' }));
    const context = new OffscreenCanvas(bitmap.width, bitmap.height).getContext('2d')!;
    context.drawImage(bitmap, 0, 0);
    const { data } = context.getImageData(0, 0, bitmap.width, bitmap.height);
    const colours = new Set<number>();
    for (let i = 0; i < data.length; i += 4) {
      colours.add((data[i]! << 16) | (data[i + 1]! << 8) | data[i + 2]!);
    }
    return colours.size;
  }, png.toString('base64'));
}

async function expectDrawn(page: Page, canvas: Locator) {
  // The canvas is drawn on demand: poll until the first frame has reached the screen.
  await expect
    .poll(async () => distinctColours(page, await screenshotCanvas(canvas)), {
      timeout: 15_000,
    })
    .toBeGreaterThanOrEqual(2);
}

test('a generated model is shown in the 3D viewer, in each display mode', async ({ page }, testInfo) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  const violations = await watchForPolicyViolations(page);
  const stage = page.getByRole('region', { name: 'Result' });

  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(`A viewer test teapot, ${testInfo.project.name} ${Date.now()}`);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await expect(stage.getByRole('button', { name: 'Make 3D model' })).toBeVisible();
  await makeModelFromStage(page, stage);
  await expect(stage.getByText('3D model ready')).toBeVisible();

  const viewer = stage.getByRole('region', { name: 'Model viewer' });
  const canvas = viewer.locator('canvas');
  await expect(canvas).toBeVisible();
  await expect(viewer.getByRole('button', { name: 'Reset view' })).toBeEnabled();
  // Check that the model draws independently of the floor grid.
  const grid = viewer.getByRole('button', { name: 'Floor grid' });
  await expect(grid).toHaveAttribute('aria-pressed', 'true');
  await grid.click();
  await expectDrawn(page, canvas);

  const modes = ['Textured', 'Colour', 'Clay', 'Wireframe'];
  for (const [index, name] of modes.entries()) {
    const button = viewer.getByRole('group', { name: 'Display mode' }).getByRole('button', { name });
    await button.click();
    for (const other of modes) {
      const pressed = other === name ? 'true' : 'false';
      await expect(viewer.getByRole('button', { name: other, exact: true })).toHaveAttribute(
        'aria-pressed',
        pressed,
      );
    }
    await expectDrawn(page, canvas);
    await grid.click();
    await saveShot(
      await viewer.screenshot({ animations: 'disabled' }),
      testInfo,
      `07-viewer-${index + 1}-${name.toLowerCase()}`,
    );
    await grid.click();
  }

  // The download card keeps working next to the viewer.
  const formats = stage.getByRole('button', { name: 'Download formats' });
  await formats.click();
  await expect(stage.getByRole('link', { name: 'Download GLB' })).toBeVisible();
  await formats.click();
  await viewer.getByRole('button', { name: 'Reset view' }).click();
  await expectDrawn(page, canvas);

  const mountedCanvas = await canvas.elementHandle();
  const tabs = stage.getByRole('group', { name: 'Creation stages' });
  await tabs.getByRole('button', { name: 'Image', exact: true }).click();
  await expect(stage.locator('canvas')).toBeHidden();
  await expect(stage.locator('canvas')).toHaveCount(1);
  await tabs.getByRole('button', { name: '3D model', exact: true }).click();
  await expect(canvas).toBeVisible();
  expect(await canvas.evaluate((current, original) => current === original, mountedCanvas)).toBe(true);
  await expect(viewer.getByRole('button', { name: 'Wireframe' })).toHaveAttribute('aria-pressed', 'true');
  await expectDrawn(page, canvas);
  await expect(grid).toHaveAttribute('aria-pressed', 'false');

  expect(errors).toEqual([]);
  expect(violations, 'the Content-Security-Policy refused nothing').toEqual([]);
});
