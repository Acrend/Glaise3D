// The advanced number fields of the 3D model form: emptying one goes back to the worker's own
// value, instead of blocking the form without a word.
import { expect, test } from '@playwright/test';
import { openGenerate, showEdit, watchForErrors } from './helpers';

test('an emptied advanced number field means the default of the worker', async ({
  page,
}, testInfo) => {
  const errors = watchForErrors(page);
  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(`An emptied field teapot, ${testInfo.project.name} ${Date.now()}`);
  await page.getByRole('button', { name: 'Generate image' }).click();

  const edit = await showEdit(page);
  const form = edit.locator('#make-3d');
  const summary = form.locator('summary').filter({ hasText: 'Advanced' });
  await summary.click();
  const submit = form.getByRole('button', { name: 'Make 3D model' });

  for (const [label, value] of [
    ['Smoothing', '8'],
    ['Geometry steps', '25'],
    ['Geometry guidance', '9'],
  ]) {
    const field = form.getByLabel(label, { exact: true });
    await field.fill(value);
    await expect(summary).toContainText('modified');
    await field.fill('');
    await expect(summary).not.toContainText('modified');
    await expect(submit).toBeEnabled();
  }

  const submission = page.waitForRequest(
    (request) =>
      request.method() === 'POST' &&
      request.url().endsWith('/api/v1/jobs') &&
      request.postDataJSON().task === 'shape.generate',
  );
  await submit.click();
  const { params } = (await submission).postDataJSON();
  expect(params).not.toHaveProperty('smoothing');
  expect(params).not.toHaveProperty('geometry_steps');
  expect(params).not.toHaveProperty('geometry_guidance');
  expect(errors).toEqual([]);
});
