// "New 3D variant" takes the user to the form that makes another 3D model of the picture, and the
// focus with it, so a keyboard or screen reader user lands where the choice is made.
import { expect, test } from '@playwright/test';
import { openGenerate, watchForErrors } from './helpers';

test('"New 3D variant" focuses the first control of the variant form', async ({ page }, testInfo) => {
  const errors = watchForErrors(page);
  const stage = page.getByRole('region', { name: 'Result' });
  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(`A variant teapot, ${testInfo.project.name} ${Date.now()}`);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible();

  await stage.getByRole('button', { name: 'New 3D variant' }).press('Enter');
  const form = page.locator('#make-3d');
  const first = form.getByRole('group', { name: 'Geometry detail' }).getByRole('button').first();
  await expect(first).toHaveText(/^Fast/);
  await expect(first).toBeFocused();
  await expect(first).toBeInViewport();
  expect(errors).toEqual([]);
});
