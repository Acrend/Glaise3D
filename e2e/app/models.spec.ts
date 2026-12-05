import { expect, test } from '@playwright/test';
import { expectNoHorizontalScroll, screenshot, watchForErrors } from './helpers';

test('the Models window downloads and deletes the animation model', async ({
  page,
  request,
}, testInfo) => {
  const errors = watchForErrors(page);
  const filesUrl = '/api/v1/models/unimate/files';
  // Other projects share the demo cache. Begin with a missing model on each run.
  expect((await request.delete(filesUrl)).ok()).toBe(true);

  await page.goto('/');
  const openModels = page.getByRole('banner').getByRole('button', { name: 'Models', exact: true });
  await openModels.click();
  const models = page.getByRole('dialog', { name: 'Models' });
  const animation = models.getByRole('article', {
    name: 'UniMate (simulated)',
  });
  const state = animation.getByRole('status');
  await expect(animation.getByText('Commercial use: forbidden')).toBeVisible();
  await expect(animation.getByRole('link', { name: 'CC BY-NC 4.0' })).toBeVisible();
  await expect(state).toHaveText('Missing');
  await screenshot(page, testInfo, '33-models-1-missing');

  await animation.getByRole('button', { name: 'Download', exact: true }).click();
  await expect(state).toHaveText('Complete');
  await expect(animation.getByText(/on disk/)).toBeVisible();
  await screenshot(page, testInfo, '33-models-2-complete');

  await animation.getByRole('button', { name: 'Delete files' }).click();
  const confirmation = animation.getByRole('group', {
    name: 'Delete the local files for UniMate (simulated)?',
  });
  await expect(confirmation.getByRole('button', { name: 'Cancel' })).toBeFocused();
  await confirmation.getByRole('button', { name: 'Delete files' }).click();
  await expect(state).toHaveText('Missing');
  await page.keyboard.press('Escape');
  await expect(models).toBeHidden();
  await expect(openModels).toBeFocused();
  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});
