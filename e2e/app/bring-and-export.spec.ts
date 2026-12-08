// Two more ways through the studio: bringing a picture instead of generating one, and exporting
// a finished 3D model again with another preset. Named screenshots go to data/shots/app/<project>/.
import { expect, test } from '@playwright/test';
import {
  expectNoHorizontalScroll,
  orangePng,
  screenshot,
  openGenerate,
  showEdit,
  showHistory,
  showSceneOnPhone,
  switchLanguage,
} from './helpers';

test('a picture brought by the user becomes a 3D model', async ({ page }, testInfo) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  const stage = page.getByRole('region', { name: 'Result' });
  const card = page.getByRole('region', { name: 'Identity card' });
  const history = page.getByRole('region', { name: 'History' });
  const fileName = `my-teapot-${testInfo.project.name}-${Date.now()}.png`;

  await page.goto('/');
  await openGenerate(page);
  await page.getByRole('button', { name: 'From an image' }).click();
  await expect(page.getByRole('heading', { name: 'Your picture' })).toBeVisible();
  await screenshot(page, testInfo, '08-import-1-panel');

  // A file that is not a picture is refused, in the language of the interface.
  await page.getByLabel('Choose a picture').setInputFiles({
    name: 'notes.png',
    mimeType: 'image/png',
    buffer: Buffer.from('this is plain text, not a picture'),
  });
  await expect(page.getByRole('alert')).toHaveText(
    'This file is not a PNG, JPEG or WebP picture of 64 MB at most.',
  );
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
  await showHistory(page);
  await expect(
    history.getByRole('button', {
      name: new RegExp(`Imported picture ${fileName}`),
    }),
  ).toBeVisible();
  await showSceneOnPhone(page);
  await screenshot(page, testInfo, '08-import-3-done');

  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible();
  await showHistory(page);
  await expect(
    history.getByRole('button', {
      name: new RegExp(`3D model From the picture "${fileName}"`),
    }),
  ).toBeVisible();
  await screenshot(page, testInfo, '08-import-4-model');

  await switchLanguage(page, 'Français');
  await showHistory(page, 'Historique');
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
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(`An export test teapot, ${testInfo.project.name} ${Date.now()}`);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible();

  const edit = await showEdit(page);
  const form = edit.getByRole('form', { name: 'Export again' });
  await expect(form).toBeVisible();
  await screenshot(page, testInfo, '09-export-1-offer');

  await form.getByLabel('Export').selectOption('game');
  await form.getByRole('button', { name: 'Export again' }).click();

  // The export is the selected job: a new model, with its facts, viewer and download.
  await expect(stage.locator('.stage-state').getByText('3D model export')).toBeVisible();
  await expect(stage.getByText('3D model ready')).toBeVisible();
  await expect(stage.getByRole('region', { name: 'Model viewer' }).locator('canvas')).toBeVisible();
  const formats = stage.getByRole('button', { name: 'Download formats' });
  await formats.click();
  await expect(stage.getByRole('link', { name: 'Download GLB' })).toBeVisible();
  await formats.click();
  const facts = stage.getByRole('heading', { name: 'Facts' }).locator('xpath=..');
  // The preset is told with the words of the form, and the path of the latent is not a fact to read.
  await expect(facts.getByText('Game: 60k triangles, 2K textures')).toBeVisible();
  await expect(facts.getByText(/jobs\//)).toHaveCount(0);
  // The facts the shape worker adds have words, in both languages, and no raw key or JSON.
  const factValue = (card: typeof facts, label: string) =>
    card.locator('dt').filter({ hasText: label }).locator('+ dd');
  await expect(factValue(facts, 'Faces requested')).toHaveText('60,000');
  await expect(factValue(facts, 'Picture projected onto the texture')).toHaveText(/^(Yes|No)$/);
  await expect(facts.getByText(/requested_face_count|reprojection|\{/)).toHaveCount(0);
  await switchLanguage(page, 'Français');
  // The region takes the French name too.
  const informations = page
    .getByRole('region', { name: 'Résultat' })
    .getByRole('heading', { name: 'Informations' })
    .locator('xpath=..');
  await expect(factValue(informations, 'Faces demandées')).toHaveText(/^60\s000$/);
  await expect(factValue(informations, 'Image projetée sur la texture')).toHaveText(/^(Oui|Non)$/);
  await switchLanguage(page, 'English');
  await showHistory(page);
  await expect(
    history
      .getByRole('button', {
        name: /3D model export Exported again, game setting/,
      })
      .first(),
  ).toBeVisible();
  await screenshot(page, testInfo, '09-export-2-done');

  // An export can be exported again too.
  await showEdit(page);
  await expect(form).toBeVisible();

  await switchLanguage(page, 'Français');
  await expect(
    page.getByRole('complementary', { name: 'Éditer' }).getByRole('form', { name: 'Exporter à nouveau' }),
  ).toBeVisible();
  await showHistory(page, 'Historique');
  await expect(
    page
      .getByRole('region', { name: 'Historique' })
      .getByRole('button', {
        name: /Export du modèle 3D Exporté à nouveau, réglage jeu/,
      })
      .first(),
  ).toBeVisible();
  await screenshot(page, testInfo, '09-export-3-french');

  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});

test('Export again submits advanced texture and smoothing settings', async ({ page }, testInfo) => {
  const stage = page.getByRole('region', { name: 'Result' });
  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(
    `An advanced export teapot, ${testInfo.project.name} ${Date.now()}`,
  );
  await page.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible();

  const edit = await showEdit(page);
  const form = edit.getByRole('form', { name: 'Export again' });
  const summary = form.locator('summary').filter({ hasText: 'Advanced' });
  const textureSize = form.getByLabel('Texture size', { exact: true });
  const smoothing = form.getByLabel('Smoothing', { exact: true });
  await expect(summary).toBeVisible();
  await expect(textureSize).toBeHidden();
  await form.getByLabel('Export').selectOption('game');
  await summary.click();
  await expect(textureSize.locator('option:checked')).toHaveText('Use preset (2,048)');
  await expect(form.getByLabel('Geometry steps')).toHaveCount(0);
  await expect(form.getByLabel('Geometry guidance')).toHaveCount(0);
  await textureSize.selectOption({ label: '1,024' });
  await smoothing.fill('8');
  await expect(summary).toContainText('modified');

  await form.getByRole('button', { name: 'Reset', exact: true }).click();
  await expect(textureSize.locator('option:checked')).toHaveText('Use preset (2,048)');
  await expect(smoothing).toHaveValue('0');
  await expect(summary).not.toContainText('modified');
  await textureSize.selectOption({ label: '1,024' });
  await smoothing.fill('8');
  await summary.scrollIntoViewIfNeeded();
  await screenshot(page, testInfo, '40-advanced');

  const submission = page.waitForRequest(
    (request) =>
      request.method() === 'POST' &&
      request.url().endsWith('/api/v1/jobs') &&
      request.postDataJSON().task === 'shape.export',
  );
  await form.getByRole('button', { name: 'Export again' }).click();
  const { params } = (await submission).postDataJSON();
  expect(params).toMatchObject({ texture_size: 1024, smoothing: 8 });

  await showSceneOnPhone(page);
  await expect(stage.locator('.stage-state').getByText('3D model export')).toBeVisible();
  await expect(stage.getByText('3D model ready')).toBeVisible();
  const card = stage.getByRole('region', { name: 'Identity card' });
  await expect(card.getByText('Texture size', { exact: true })).toBeVisible();
  await expect(card.getByText('1,024', { exact: true })).toBeVisible();
  await expect(card.getByText('Smoothing', { exact: true })).toBeVisible();
  await expect(card.getByText('8', { exact: true })).toBeVisible();
});

test('Export again reports the changed cleaning settings on the new version', async ({ page }, testInfo) => {
  const stage = page.getByRole('region', { name: 'Result' });
  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(
    `A cleaning export teapot, ${testInfo.project.name} ${Date.now()}`,
  );
  await page.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible();

  const edit = await showEdit(page);
  const form = edit.getByRole('form', { name: 'Export again' });
  await form.locator('summary').filter({ hasText: 'Advanced' }).click();
  const cleaning = form.getByRole('group', { name: 'Cleaning' });
  const removeWalls = cleaning.getByRole('switch', { name: 'Remove hidden walls' });
  const closeOpenings = cleaning.getByRole('switch', { name: 'Close the openings' });
  const loosePieces = cleaning.getByRole('slider', { name: 'Loose pieces' });
  await expect(removeWalls).toBeVisible();
  await expect(removeWalls).toBeChecked();
  await expect(closeOpenings).toBeVisible();
  await expect(closeOpenings).not.toBeChecked();
  await expect(loosePieces).toBeVisible();
  await expect(loosePieces).toHaveValue('0.1');
  await expect(cleaning.getByRole('spinbutton', { name: 'Loose pieces (%)' })).toHaveValue('0.1');
  await closeOpenings.check();
  await removeWalls.uncheck();
  await screenshot(page, testInfo, '41-cleaning');

  await form.getByRole('button', { name: 'Export again' }).click();
  await showSceneOnPhone(page);
  await expect(stage.locator('.stage-state').getByText('3D model export')).toBeVisible();
  await expect(stage.getByText('3D model ready')).toBeVisible();
  const card = stage.getByRole('region', { name: 'Identity card' });
  await expect(card.getByText('Openings closed', { exact: true })).toBeVisible();
  await expect(card.getByText('Hidden walls kept', { exact: true })).toBeVisible();
  await expect(card.getByText('Open edges', { exact: true })).toBeVisible();
});

test('an export with nvdiffrast, downloaded with its licence accepted, forbids commercial use', async ({
  page,
  request,
}, testInfo) => {
  const stage = page.getByRole('region', { name: 'Result' });
  // nvdiffrast is downloaded from the Models window only (ADR 0057). Other projects share the
  // demo cache: begin with it missing on each run.
  expect((await request.delete('/api/v1/models/nvdiffrast/files')).ok()).toBe(true);
  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(
    `A rasteriser export teapot, ${testInfo.project.name} ${Date.now()}`,
  );
  await page.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible();

  const edit = await showEdit(page);
  const form = edit.getByRole('form', { name: 'Export again' });
  // The rasteriser is the bake engine, offered as cards that show each one's licence.
  const bake = form.getByRole('group', { name: 'Bake' });
  await expect(bake.getByRole('radio', { name: 'Glaise3D rasteriser' })).toBeChecked();
  await expect(bake.getByText('Commercial use: forbidden', { exact: true })).toBeVisible();
  await bake.getByRole('radio', { name: 'nvdiffrast' }).check();
  await bake.scrollIntoViewIfNeeded();
  await screenshot(page, testInfo, '42-rasteriser-1-choice');

  // Not on the machine yet: the form sends the person to the Models window, which shows the
  // licence and asks for the user's agreement before downloading.
  await form.getByRole('button', { name: 'Download in Models' }).click();
  const models = page.getByRole('dialog', { name: 'Models' });
  const nvdiffrast = models.getByRole('article', { name: 'nvdiffrast' });
  await expect(nvdiffrast.getByText('Commercial use: forbidden')).toBeVisible();
  await expect(
    nvdiffrast.getByRole('link', { name: 'NVIDIA Source Code License (non-commercial)' }),
  ).toBeVisible();
  await expect(nvdiffrast.getByRole('status')).toHaveText('Missing');
  await nvdiffrast.getByRole('button', { name: 'Download', exact: true }).click();
  const consent = nvdiffrast.getByRole('group', { name: 'Non-commercial licence' });
  await expect(consent).toBeVisible();
  await screenshot(page, testInfo, '42-rasteriser-2-consent');
  await consent.getByRole('button', { name: 'Agree and download' }).click();
  await expect(nvdiffrast.getByRole('status')).toHaveText('Complete', { timeout: 20_000 });
  await page.keyboard.press('Escape');
  await expect(models).toBeHidden();
  await expect(form.getByRole('button', { name: 'Download in Models' })).toBeHidden();

  await form.getByRole('button', { name: 'Export again' }).click();
  await showSceneOnPhone(page);
  await expect(stage.locator('.stage-state').getByText('3D model export')).toBeVisible();
  await expect(stage.getByText('3D model ready')).toBeVisible();
  const card = stage.getByRole('region', { name: 'Identity card' });
  await expect(card.getByText('Commercial use: forbidden', { exact: true })).toBeVisible();
  await expect(card.getByText('Because of nvdiffrast', { exact: true })).toBeVisible();
  await expect(card.getByText('Rasteriser', { exact: true })).toBeVisible();
  await expect(card.getByText('nvdiffrast', { exact: true })).toBeVisible();
  await screenshot(page, testInfo, '42-rasteriser-3-result');
});
