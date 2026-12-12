// "Make 3D model" under a picture and "Create the rig and animations" beside a model without a
// rig open the generation panel on that creation, with only the settings that apply.
import { expect, test } from '@playwright/test';
import { openGenerate, screenshot, showSceneOnPhone, watchForErrors } from './helpers';

test('a picture and a model continue in a focused generation panel', async ({ page }, testInfo) => {
  test.setTimeout(90_000);
  const errors = watchForErrors(page);
  const stage = page.getByRole('region', { name: 'Result' });

  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(`A focused panel teapot ${testInfo.project.name} ${Date.now()}`);
  await page.getByRole('button', { name: 'Generate image' }).click();

  // On a picture: the 3D model and what follows it, no prompt and no switch to skip the model.
  await stage.getByRole('button', { name: 'Make 3D model' }).click({ timeout: 15_000 });
  const modelPanel = page.getByRole('dialog', { name: 'Make 3D model' });
  await expect(modelPanel).toBeVisible();
  await expect(modelPanel.getByLabel('Prompt')).toHaveCount(0);
  await expect(modelPanel.getByRole('switch', { name: '3D model' })).toHaveCount(0);
  await expect(modelPanel.getByRole('group', { name: 'Geometry detail' })).toBeVisible();
  await expect(modelPanel.getByRole('switch', { name: 'Rig' })).toBeVisible();
  await screenshot(page, testInfo, '25-focus-1-model');
  await modelPanel.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(modelPanel).toBeHidden();
  await expect(stage.getByText('3D model ready')).toBeVisible({ timeout: 30_000 });

  // On a model without a rig: the rig and its clips only.
  await showSceneOnPhone(page);
  const makeRig = stage.getByRole('button', { name: 'Create the rig and animations' });
  await makeRig.click();
  const rigPanel = page.getByRole('dialog', { name: 'Create the rig and animations' });
  await expect(rigPanel).toBeVisible();
  await expect(rigPanel.getByRole('group', { name: 'Geometry detail' })).toHaveCount(0);
  await expect(rigPanel.getByLabel('Rig tries')).toHaveText('1');
  await expect(rigPanel.getByRole('switch', { name: 'Usual clips right after' })).toBeVisible();
  await screenshot(page, testInfo, '25-focus-2-rig');
  await rigPanel.getByRole('button', { name: 'Create the rig and animations' }).click();
  await expect(rigPanel).toBeHidden();
  await expect(stage.getByText('Rig ready')).toBeVisible({ timeout: 30_000 });

  // Once the model has a rig, the button is gone from its tab.
  await stage.getByRole('group', { name: 'Creation stages' }).getByRole('button', { name: '3D model' }).click();
  await expect(makeRig).toHaveCount(0);
  // The garment chain belongs to this rig and ends in a cut that can be tried on.
  await stage.getByRole('button', { name: 'Textile animation', exact: true }).click();
  await stage.getByRole('button', { name: 'Add a garment to Upper body' }).click();
  const garment = 'sage linen top';
  await stage.getByLabel('What garment?').fill(garment);
  await stage.getByRole('button', { name: 'Make the garment' }).click();
  const tryOn = stage.getByRole('button', { name: `Try on ${garment}` });
  const takeOff = stage.getByRole('button', { name: `Take off ${garment}` });
  await expect(tryOn.or(takeOff)).toBeEnabled({ timeout: 45_000 });
  if (await tryOn.isVisible()) await tryOn.click();
  await expect(takeOff).toHaveAttribute('aria-pressed', 'true');
  await expect(stage.getByRole('button', { name: 'Breeze test' })).toBeEnabled();
  await screenshot(page, testInfo, '25-focus-3-textile');
  expect(errors).toEqual([]);
});
