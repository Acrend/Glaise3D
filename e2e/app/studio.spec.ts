// The application in demo mode, as a visitor uses it: from a prompt to an image to a 3D model.
// Named screenshots go to data/shots/app/<project>/; CI uploads them with every run as the
// visual evidence for a change to the interface.
import { expect, test } from './test';
import {
  expectNoHorizontalScroll,
  expectWholeChipNames,
  screenshot,
  watchForErrors,
  openGenerate,
  showHistory,
  switchLanguage,
  makeModelFromStage,
} from './helpers';

test('a prompt becomes an image, then a 3D model', async ({ page, request }, testInfo) => {
  const errors = watchForErrors(page);
  const prompt = `A glazed teapot, ${testInfo.project.name} ${Date.now()}`;
  const stage = page.getByRole('region', { name: 'Result' });
  const workers = page.getByRole('list', { name: 'Workers' });

  await page.goto('/');
  await expect(page.getByRole('button', { name: 'Demo' })).toBeVisible();
  await expect(workers.getByRole('listitem')).toHaveCount(5);
  expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThanOrEqual(
    page.viewportSize()!.height,
  );
  await screenshot(page, testInfo, '01-studio');
  await openGenerate(page);
  await expect(page.getByRole('button', { name: 'Generate image' })).toBeDisabled();

  // Text to image.
  await page.getByLabel('Prompt').fill(prompt);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await expect(stage.getByRole('progressbar')).toBeVisible();
  await screenshot(page, testInfo, '02-image-running');
  await expectWholeChipNames(page);
  await expect(stage.getByRole('img', { name: `Generated image for: ${prompt}` })).toBeVisible();

  // The identity card says which model made it and what its licence allows.
  const card = page.getByRole('region', { name: 'Identity card' });
  await expect(card.getByText('FLUX.2 klein 4B (simulated)')).toBeVisible();
  // Twice: the licence of the model, and what it means for the use of this result.
  await expect(card.getByText('Commercial use: allowed')).toHaveCount(2);
  await screenshot(page, testInfo, '03-image-done');

  // Image to 3D.
  await makeModelFromStage(page, stage);
  await expect(stage.getByText('3D model ready')).toBeVisible();
  // TRELLIS.2 reads the picture through DINOv3, whose licence sets conditions.
  await expect(card.getByText('Commercial use: conditions apply')).toHaveCount(2);

  // The licence chip is a button: it opens what the user may do with the result, and a click
  // anywhere else, or Escape, closes it.
  const licence = stage.getByRole('button', {
    name: 'Commercial use: conditions apply. What you may do with this result',
  });
  await expect(licence).toHaveAttribute('aria-expanded', 'false');
  await licence.click();
  const rights = page.getByRole('region', { name: 'What you may do with it' });
  await expect(rights.getByText('You cannot', { exact: true })).toBeVisible();
  await expect(rights.getByText('Models that made it')).toBeVisible();
  await screenshot(page, testInfo, '04-licence-open');
  // On a phone the panel covers the stage: the header is outside it on every screen.
  await page.getByRole('banner').click({ position: { x: 4, y: 4 } });
  await expect(rights).toBeHidden();
  await licence.click();
  await expect(rights).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(rights).toBeHidden();
  await expect(licence).toBeFocused();

  const formats = stage.getByRole('button', { name: 'Download formats' });
  await formats.click();
  const download = stage.getByRole('link', { name: 'Download GLB' });
  const file = await request.get((await download.getAttribute('href'))!);
  expect(file.status()).toBe(200);
  expect((await file.body()).subarray(0, 4).toString()).toBe('glTF');
  await formats.click();

  // The budget of the demo does not hold both models on the GPU: the image model was parked.
  await expect(workers.getByRole('button', { name: /^Image:/ })).toHaveAttribute('data-where', 'ram');
  await expect(workers.getByRole('button', { name: /^3D:/ })).toHaveAttribute('data-where', 'gpu');

  // Both jobs are in the history, and picking the first one shows its image again.
  const history = page.getByRole('region', { name: 'History' });
  await showHistory(page);
  await history.getByRole('button', { name: new RegExp(`Image ${prompt}`) }).click();
  await expect(stage.getByRole('img', { name: `Generated image for: ${prompt}` })).toBeVisible();
  await showHistory(page);
  await history
    .getByRole('button', { name: /3D model/ })
    .first()
    .click();
  await expect(stage.getByText('3D model ready')).toBeVisible();
  await screenshot(page, testInfo, '04-model-done');

  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});

test('several images are made at once, and one gives its settings back', async ({
  page,
  request,
}, testInfo) => {
  const prompt = `A batch teapot, ${testInfo.project.name} ${Date.now()}`;
  const stage = page.getByRole('region', { name: 'Result' });
  const landscape = page.getByLabel('Landscape, 1216 × 832');

  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(prompt);
  await landscape.check();
  await page.getByLabel('Seed (optional)').fill('41');
  // The exact number is typed or stepped; out of range, the form says so and will not send.
  const count = page.getByLabel('Number of images');
  await count.fill('17');
  await expect(page.getByText('Enter a whole number of images from 1 to 16.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Generate image' })).toBeDisabled();
  await count.fill('1');
  await page.getByRole('button', { name: 'One image more' }).click();
  await expect(count).toHaveValue('2');
  // Three: a number the old drop-down of 1, 2 or 4 could not send.
  await page.getByRole('button', { name: 'One image more' }).click();
  await expect(count).toHaveValue('3');
  await screenshot(page, testInfo, '26-batch');
  await page.getByRole('button', { name: 'Generate image' }).click();

  // Three jobs, with the seed that was given and the ones after it.
  await expect
    .poll(async () => {
      const { jobs } = await (await request.get('/api/v1/jobs?limit=50')).json();
      return jobs
        .filter((job: { params: { prompt?: string } }) => job.params.prompt === prompt)
        .map((job: { params: { seed?: number } }) => job.params.seed)
        .sort();
    })
    .toEqual([41, 42, 43]);
  // The first of the batch is the one shown.
  await expect(stage.getByRole('img', { name: `Generated image for: ${prompt}` })).toBeVisible();

  // The form is changed, then the image gives back what made it.
  await openGenerate(page);
  await page.getByLabel('Prompt').fill('something else');
  await page.getByLabel('Seed (optional)').fill('');
  await page.getByLabel('Square, 1024 × 1024').check();
  await page.keyboard.press('Escape');
  await stage.getByRole('button', { name: 'Use these settings again' }).click();
  await expect(page.getByLabel('Prompt')).toHaveValue(prompt);
  await expect(page.getByLabel('Prompt')).toBeFocused();
  await expect(landscape).toBeChecked();
  await expect(page.getByLabel('Seed (optional)')).toHaveValue('41');
});

test('a running job can be cancelled', async ({ page }, testInfo) => {
  const stage = page.getByRole('region', { name: 'Result' });
  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(`To be cancelled, ${testInfo.project.name} ${Date.now()}`);
  // The simulated picture is over in about a second, sometimes before the click on Cancel reaches
  // it in a slow window: this one is asked to last twenty seconds.
  await page.route('**/api/v1/jobs', async (route) => {
    const sent = route.request();
    const body = sent.method() === 'POST' ? sent.postDataJSON() : null;
    if (body?.task !== 'image.generate') return route.continue();
    await route.continue({
      postData: JSON.stringify({ ...body, params: { ...body.params, simulate_seconds: 20 } }),
    });
  });
  await page.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Cancel' }).click();
  await expect(stage.getByText('This job was cancelled.')).toBeVisible();
  await screenshot(page, testInfo, '05-cancelled');
});

test('the interface speaks French and remembers it', async ({ page }, testInfo) => {
  await page.goto('/');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await switchLanguage(page, 'Français');

  await expect(page.locator('html')).toHaveAttribute('lang', 'fr');
  // The catalogue uses a typographic apostrophe.
  await page.getByRole('banner').getByRole('button', { name: 'Générer', exact: true }).click();
  await expect(page.getByRole('button', { name: /Générer l.image/ })).toBeVisible();
  await page.keyboard.press('Escape');
  await showHistory(page, 'Historique');
  await expect(page.getByRole('region', { name: 'Historique' })).toBeVisible();
  await screenshot(page, testInfo, '06-french');
  await expectNoHorizontalScroll(page);

  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('lang', 'fr');
});
