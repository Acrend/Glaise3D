// Painting a 3D model again from its picture, with UltraTex or MV-Adapter. UltraTex forbids
// commercial use and is downloaded from the Models window only, after the user accepts its
// licence: the card is blocked until then, sends the person to the window, and the repaint becomes
// a new version of the model. MV-Adapter paints the colours only and asks for no consent.
// Screenshots go to data/shots/app/<project>/.
import { expect, test } from '@playwright/test';
import {
  expectNoHorizontalScroll,
  openGenerate,
  screenshot,
  screenshotOf,
  showEdit,
  showSceneOnPhone,
  watchForErrors,
} from './helpers';

test('a model is painted again once UltraTex is downloaded with its licence accepted', async ({
  page,
  request,
}, testInfo) => {
  const errors = watchForErrors(page);
  const stage = page.getByRole('region', { name: 'Result' });
  // Other projects share the demo cache. Begin with a missing model on each run.
  expect((await request.delete('/api/v1/models/ultratex/files')).ok()).toBe(true);

  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(`A repaint teapot, ${testInfo.project.name} ${Date.now()}`);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible({ timeout: 15_000 });

  // The card is there, with its licence, and cannot start while the model is not on the machine.
  const edit = await showEdit(page);
  const form = edit.getByRole('form', { name: 'Repaint the model' });
  await expect(form).toBeVisible();
  // UltraTex is the task's own model, chosen until the person picks another.
  await expect(form.getByLabel('Model')).toHaveValue('ultratex');
  await expect(form.getByRole('switch', { name: 'Metal and roughness too' })).toBeChecked();
  // UltraTex's painting alone unless asked: the picture is not projected over it by default.
  await expect(form.getByRole('switch', { name: 'Project the picture on top' })).not.toBeChecked();
  await expect(form.getByText('Commercial use: forbidden')).toBeVisible();
  const repaint = form.getByRole('button', { name: 'Repaint', exact: true });
  await expect(repaint).toBeDisabled();
  await expect(form.getByText(/UltraTex \(simulated\) is not on this computer yet/)).toBeVisible();
  await form.scrollIntoViewIfNeeded();
  await screenshotOf(form, testInfo, '45-repaint-1-blocked');

  // It opens the Models window on that model, which asks for the licence before downloading.
  await form.getByRole('button', { name: 'Download in Models' }).click();
  const models = page.getByRole('dialog', { name: 'Models' });
  const ultratex = models.getByRole('article', { name: 'UltraTex (simulated)' });
  await expect(ultratex.getByText('Commercial use: forbidden')).toBeVisible();
  await expect(ultratex.getByRole('status')).toHaveText('Missing');
  await ultratex.getByRole('button', { name: 'Download', exact: true }).click();
  const consent = ultratex.getByRole('group', { name: 'Non-commercial licence' });
  await expect(consent).toBeVisible();
  await screenshot(page, testInfo, '45-repaint-2-consent');
  await consent.getByRole('button', { name: 'Agree and download' }).click();
  await expect(ultratex.getByRole('status')).toHaveText('Complete', { timeout: 20_000 });
  await page.keyboard.press('Escape');
  await expect(models).toBeHidden();

  // Now the repaint runs and becomes the selected version of the model.
  await expect(repaint).toBeEnabled();
  await form.getByRole('switch', { name: 'Metal and roughness too' }).uncheck();
  await repaint.click();
  await showSceneOnPhone(page);
  await expect(stage.locator('.stage-state').getByText('Repaint', { exact: true })).toBeVisible();
  await expect(stage.getByText('3D model ready')).toBeVisible({ timeout: 30_000 });
  await expect(stage.getByRole('region', { name: 'Model viewer' }).locator('canvas')).toBeVisible();

  // The facts of the result have words and no path; the model keeps its restriction.
  const facts = stage.getByRole('heading', { name: 'Facts' }).locator('xpath=..');
  const factValue = (label: string) =>
    facts.locator('dt').filter({ hasText: label }).locator('+ dd');
  await expect(factValue('Metal and roughness painted')).toHaveText('No');
  await expect(factValue('Picture projected onto the texture')).toHaveText('No');
  await expect(factValue('Surface painted')).toHaveText(/^\d+%$/);
  await expect(factValue('Fit to the picture')).toHaveText(/^\d+%$/);
  await expect(facts.getByText('Camera angle')).toBeVisible();
  await expect(facts.getByText(/jobs\/|source_|\{/)).toHaveCount(0);
  const card = stage.getByRole('region', { name: 'Identity card' });
  // Twice: the badge of the model that made it, and the verdict of the whole line.
  await expect(card.getByText('Commercial use: forbidden', { exact: true })).toHaveCount(2);
  // UltraTex made the result itself, so the card names its licence rather than a "because of".
  await expect(card.getByText(/FLUX Non-Commercial License/)).toBeVisible();

  // The version strip lists it after the model it came from, and it is the selected one; the
  // line of the creation shows the step too.
  await expect(stage.getByRole('button', { name: '2 Repainted', exact: true })).toHaveAttribute(
    'aria-current',
    'true',
  );
  const creation = stage.getByRole('region', { name: 'In this creation' });
  await expect(creation.getByRole('button', { name: /^Repaint/ })).toBeVisible();
  await screenshot(page, testInfo, '45-repaint-3-result');
  // On a phone the scene took the screen: open the panel again.
  await screenshotOf(await showEdit(page), testInfo, '45-repaint-4-edit');

  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});

test('MV-Adapter repaints the colours only and asks for no consent', async ({
  page,
  request,
}, testInfo) => {
  const errors = watchForErrors(page);
  const stage = page.getByRole('region', { name: 'Result' });
  expect((await request.delete('/api/v1/models/mv-adapter/files')).ok()).toBe(true);

  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(`A repaint kettle, ${testInfo.project.name} ${Date.now()}`);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible({ timeout: 15_000 });

  // Chosen in the card: no metal and roughness to offer, and a licence that allows commercial use
  // within its conditions.
  const edit = await showEdit(page);
  const form = edit.getByRole('form', { name: 'Repaint the model' });
  await form.getByLabel('Model').selectOption('mv-adapter');
  await expect(form.getByRole('switch', { name: 'Metal and roughness too' })).toHaveCount(0);
  await expect(form.getByText(/MV-Adapter \(simulated\) paints the colours only/)).toBeVisible();
  await expect(form.getByText('Commercial use: conditions apply')).toBeVisible();
  const repaint = form.getByRole('button', { name: 'Repaint', exact: true });
  await expect(repaint).toBeDisabled();
  await expect(
    form.getByText(/MV-Adapter \(simulated\) is not on this computer yet: download it/),
  ).toBeVisible();
  await form.scrollIntoViewIfNeeded();
  await screenshotOf(form, testInfo, '46-repaint-mv-1-chosen');

  // Downloaded from the Models window with no licence to accept first.
  await form.getByRole('button', { name: 'Download in Models' }).click();
  const models = page.getByRole('dialog', { name: 'Models' });
  const adapter = models.getByRole('article', { name: 'MV-Adapter (simulated)' });
  await adapter.getByRole('button', { name: 'Download', exact: true }).click();
  await expect(adapter.getByRole('group', { name: 'Non-commercial licence' })).toHaveCount(0);
  await expect(adapter.getByRole('status')).toHaveText('Complete', { timeout: 20_000 });
  await page.keyboard.press('Escape');
  await expect(models).toBeHidden();

  await expect(repaint).toBeEnabled();
  await repaint.click();
  await showSceneOnPhone(page);
  await expect(stage.getByText('3D model ready')).toBeVisible({ timeout: 30_000 });
  const facts = stage.getByRole('heading', { name: 'Facts' }).locator('xpath=..');
  const factValue = (label: string) =>
    facts.locator('dt').filter({ hasText: label }).locator('+ dd');
  await expect(factValue('Metal and roughness painted')).toHaveText('No');
  const card = stage.getByRole('region', { name: 'Identity card' });
  await expect(card.getByText(/CreativeML Open RAIL\+\+-M/)).toBeVisible();
  await expect(card.getByText('Commercial use: forbidden', { exact: true })).toHaveCount(0);
  await screenshot(page, testInfo, '46-repaint-mv-2-result');

  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});
