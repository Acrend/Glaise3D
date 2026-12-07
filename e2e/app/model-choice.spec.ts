// The model of each role is chosen in the Models window; a job uses it and says so on its
// identity card. A workflow sets the choices of several roles at once.
import { expect, test } from '@playwright/test';
import { expectNoHorizontalScroll, openGenerate, screenshot, watchForErrors } from './helpers';

test('the chosen image model runs the job and a workflow changes the choices', async ({
  page,
}, testInfo) => {
  const errors = watchForErrors(page);
  const prompt = `A glazed teapot, ${testInfo.project.name} ${Date.now()}`;
  await page.goto('/');
  // Begin from the defaults, whatever an earlier run saved in this browser.
  await page.evaluate(() => localStorage.removeItem('glaise3d.model-choices'));
  await page.reload();

  await page.getByRole('banner').getByRole('button', { name: 'Models', exact: true }).click();
  const models = page.getByRole('dialog', { name: 'Models' });
  const klein = models.getByRole('radio', { name: 'Use for Image — FLUX 3 Klein (simulated)' });
  await klein.check();
  await expect(klein).toBeChecked();
  await expect(klein.locator('..').getByText('In use')).toBeVisible();
  await screenshot(page, testInfo, '34-model-choice-1-image');

  // A workflow names its models: using it moves the choice of the shape role.
  const aligned = models.getByRole('article', { name: 'Aligned on the image' });
  await aligned.getByRole('button', { name: 'Use this workflow' }).click();
  await expect(aligned.getByRole('button', { name: 'In use' })).toBeVisible();
  await expect(
    models.getByRole('radio', { name: 'Use for 3D model — Pixal3D (simulated)' }),
  ).toBeChecked();
  await screenshot(page, testInfo, '34-model-choice-2-workflow');

  // The default chain brings the choices back.
  const standard = models.getByRole('article', { name: 'Default chain' });
  await standard.getByRole('button', { name: 'Use this workflow' }).click();
  await expect(standard.getByRole('button', { name: 'In use' })).toBeVisible();
  await klein.check();
  await page.keyboard.press('Escape');
  await expect(models).toBeHidden();

  await openGenerate(page);
  // The Generate dialog shows the image models as cards, the chosen one checked.
  await expect(
    page.getByRole('dialog').getByRole('radio', { name: 'FLUX 3 Klein (simulated)', exact: true }),
  ).toBeChecked();
  await page.getByLabel('Prompt').fill(prompt);
  await page.getByRole('button', { name: 'Generate image' }).click();
  const card = page.getByRole('region', { name: 'Identity card' });
  await expect(card.getByText('FLUX 3 Klein (simulated)')).toBeVisible();
  await screenshot(page, testInfo, '34-model-choice-3-identity');
  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});
