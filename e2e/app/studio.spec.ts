// The application in demo mode, as a visitor uses it: from a prompt to an image to a 3D model.
// Named screenshots go to data/shots/app/<project>/; CI uploads them with every run as the
// visual evidence for a change to the interface.
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page, type TestInfo } from '@playwright/test';

const shotsDir = fileURLToPath(new URL('../../data/shots/app/', import.meta.url));

async function screenshot(page: Page, testInfo: TestInfo, name: string) {
  const directory = join(shotsDir, testInfo.project.name);
  mkdirSync(directory, { recursive: true });
  await page.screenshot({ path: join(directory, `${name}.png`), fullPage: true });
}

/** Fails the test at its end if the page logged an error or threw. */
function watchForErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text());
  });
  page.on('pageerror', (error) => errors.push(String(error)));
  return errors;
}

async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, 'the page must not scroll sideways').toBeLessThanOrEqual(0);
}

test('a prompt becomes an image, then a 3D model', async ({ page, request }, testInfo) => {
  const errors = watchForErrors(page);
  const prompt = `A glazed teapot, ${testInfo.project.name} ${Date.now()}`;
  const stage = page.getByRole('region', { name: 'Result' });
  const workers = page.getByRole('list', { name: 'Workers' });

  await page.goto('/');
  await expect(page.getByRole('button', { name: 'Demo' })).toBeVisible();
  await expect(workers.getByRole('listitem')).toHaveCount(2);
  await expect(page.getByRole('button', { name: 'Generate image' })).toBeDisabled();
  await screenshot(page, testInfo, '01-studio');

  // Text to image.
  await page.getByLabel('Prompt').fill(prompt);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await expect(stage.getByRole('progressbar')).toBeVisible();
  await screenshot(page, testInfo, '02-image-running');
  await expect(stage.getByRole('img', { name: `Generated image for: ${prompt}` })).toBeVisible();

  // The identity card says which model made it and what its licence allows.
  const card = page.getByRole('region', { name: 'Identity card' });
  await expect(card.getByText('FLUX 3 Klein (simulated)')).toBeVisible();
  await expect(card.getByText('Commercial use: conditions apply')).toBeVisible();
  await screenshot(page, testInfo, '03-image-done');

  // Image to 3D.
  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible();
  await expect(card.getByText('Commercial use: allowed')).toBeVisible();
  const download = stage.getByRole('link', { name: 'Download GLB' });
  const file = await request.get((await download.getAttribute('href'))!);
  expect(file.status()).toBe(200);
  expect((await file.body()).subarray(0, 4).toString()).toBe('glTF');

  // The budget of the demo does not hold both models on the GPU: the image model was parked.
  await expect(workers.getByRole('listitem').filter({ hasText: 'image' })).toContainText('model in RAM');
  await expect(workers.getByRole('listitem').filter({ hasText: 'shape' })).toContainText('model on GPU');

  // Both jobs are in the history, and picking the first one shows its image again.
  const history = page.getByRole('region', { name: 'History' });
  await history.getByRole('button', { name: new RegExp(`Image ${prompt}`) }).click();
  await expect(stage.getByRole('img', { name: `Generated image for: ${prompt}` })).toBeVisible();
  await history.getByRole('button', { name: /3D model/ }).first().click();
  await expect(stage.getByText('3D model ready')).toBeVisible();
  await screenshot(page, testInfo, '04-model-done');

  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});

test('a running job can be cancelled', async ({ page }, testInfo) => {
  const stage = page.getByRole('region', { name: 'Result' });
  await page.goto('/');
  await page.getByLabel('Prompt').fill(`To be cancelled, ${testInfo.project.name} ${Date.now()}`);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Cancel' }).click();
  await expect(stage.getByText('This job was cancelled.')).toBeVisible();
  await screenshot(page, testInfo, '05-cancelled');
});

test('the interface speaks French and remembers it', async ({ page }, testInfo) => {
  await page.goto('/');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await page.getByRole('button', { name: 'Français' }).click();

  await expect(page.locator('html')).toHaveAttribute('lang', 'fr');
  // The catalogue uses a typographic apostrophe.
  await expect(page.getByRole('button', { name: /Générer l.image/ })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Historique' })).toBeVisible();
  await screenshot(page, testInfo, '06-french');
  await expectNoHorizontalScroll(page);

  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('lang', 'fr');
});
