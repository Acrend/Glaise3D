// Painting a 3D model again on every side, with UltraTex or MV-Adapter: the 3D projection, a
// repaint chained after the export or the generation of the model. UltraTex forbids commercial use
// and is downloaded from the Models window only, after the user accepts its licence: the form is
// blocked until then and sends the person to the window. MV-Adapter paints the colours only and
// asks for no consent. A repainted version, which has no generation of its own, is painted again
// from its own card. Screenshots go to data/shots/app/<project>/.
import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import type { Creation, Job } from '../../ui/src/lib/api/types';
import {
  expectNoHorizontalScroll,
  openGenerate,
  screenshot,
  screenshotOf,
  showEdit,
  showSceneOnPhone,
  watchForErrors,
} from './helpers';

async function finishedRepaint(request: APIRequestContext, creation: string): Promise<Job> {
  let found: Job | undefined;
  await expect
    .poll(
      async () => {
        const response = await request.get(`/api/v1/creations/${creation}`);
        const { jobs } = (await response.json()) as Creation;
        found = jobs.find((job) => job.task === 'shape.repaint');
        return found?.state;
      },
      { timeout: 45_000 },
    )
    .toBe('succeeded');
  return found!;
}

async function created(page: Page, send: () => Promise<void>): Promise<Job> {
  const [response] = await Promise.all([
    page.waitForResponse(
      (res) => new URL(res.url()).pathname === '/api/v1/jobs' && res.request().method() === 'POST',
    ),
    send(),
  ]);
  expect(response.ok()).toBe(true);
  return response.json();
}

test('a model exported again is painted all round once UltraTex is downloaded with its licence accepted', async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(90_000);
  const errors = watchForErrors(page);
  const stage = page.getByRole('region', { name: 'Result' });
  // Other projects share the demo cache. Begin with a missing model on each run. nvdiffrast, the
  // bake engine chosen below, is fetched here: its own download is tested with the export.
  expect((await request.delete('/api/v1/models/ultratex/files')).ok()).toBe(true);
  await expect
    .poll(async () => (await request.post('/api/v1/models/nvdiffrast/download')).status(), {
      timeout: 20_000,
    })
    .toBe(202);

  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(`A repaint teapot, ${testInfo.project.name} ${Date.now()}`);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible({ timeout: 15_000 });

  // A model made from a generation is painted again by the projection of its export.
  const edit = await showEdit(page);
  await expect(edit.getByRole('form', { name: 'Repaint the model' })).toHaveCount(0);
  const form = edit.getByRole('form', { name: 'Export again' });
  // The bake engine draws the export and the repaint's views alike.
  const bake = form.getByRole('group', { name: 'Bake' });
  await expect(bake.getByRole('radio', { name: 'Glaise3D rasteriser' })).toBeChecked();
  await bake.getByRole('radio', { name: 'nvdiffrast' }).check();
  const projection = form.getByRole('group', { name: 'Projection' });
  await expect(projection.getByRole('button', { name: /^2D · front/ })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await projection.getByRole('button', { name: /^3D · every side/ }).click();

  // UltraTex is the task's own painter, chosen until the person picks another.
  const painter = form.getByRole('group', { name: 'Painter' });
  await expect(painter.getByRole('radio', { name: 'UltraTex (simulated)' })).toBeChecked();
  await expect(painter.getByText('Commercial use: forbidden')).toBeVisible();
  await expect(form.getByRole('switch', { name: 'Metal and roughness too' })).toBeChecked();
  // The painting alone unless asked: the picture is not projected over it by default.
  await expect(form.getByRole('switch', { name: 'Add the 2D projection on top' })).not.toBeChecked();
  const send = form.getByRole('button', { name: 'Export again' });
  await expect(send).toBeDisabled();
  await expect(form.getByText(/UltraTex \(simulated\) is not on this computer yet/)).toBeVisible();
  await expect(form.getByText(/Download the painter in the Models window first/)).toBeVisible();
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

  // Now the export runs, and the control plane chains the repaint after it.
  await expect(send).toBeEnabled();
  await form.getByRole('switch', { name: 'Metal and roughness too' }).uncheck();
  const exported = await created(page, () => send.click());
  // The export is not projected: the repaint paints over it.
  expect(exported.params).toMatchObject({ reproject: false, rasteriser: 'nvdiffrast' });
  const painted = await finishedRepaint(request, exported.creation);
  expect(painted.parent).toBe(exported.id);
  expect(painted.params).toMatchObject({
    materials: false,
    reproject: false,
    rasteriser: 'nvdiffrast',
    source_picture: expect.stringContaining('cut_out'),
  });

  // The version strip lists it after the export it came from.
  await showSceneOnPhone(page);
  const version = stage.getByRole('button', { name: /^\d Repainted$/ });
  await version.click();
  await expect(version).toHaveAttribute('aria-current', 'true');
  await expect(stage.getByText('3D model ready')).toBeVisible();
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
  await expect(card.getByText('Commercial use: forbidden', { exact: true }).first()).toBeVisible();
  // UltraTex made the result itself, so the card names its licence rather than a "because of".
  await expect(card.getByText(/FLUX Non-Commercial License/)).toBeVisible();

  // The line of the creation shows the step too.
  const creation = stage.getByRole('region', { name: 'In this creation' });
  await expect(creation.getByRole('button', { name: /^Repaint/ })).toBeVisible();
  await screenshot(page, testInfo, '45-repaint-3-result');
  // A repainted version has no generation of its own: its card paints it again as it is, with
  // the bake engine chosen there. On a phone the scene took the screen: open the panel again.
  const again = (await showEdit(page)).getByRole('form', { name: 'Repaint the model' });
  await expect(again.getByLabel('Bake', { exact: true })).toHaveValue('nvdiffrast');
  await expect(again.getByRole('button', { name: 'Repaint', exact: true })).toBeEnabled();
  await screenshotOf(await showEdit(page), testInfo, '45-repaint-4-edit');

  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});

test('the Generate dialog chains a 3D repaint by MV-Adapter, which asks for no consent', async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(90_000);
  const errors = watchForErrors(page);
  const stage = page.getByRole('region', { name: 'Result' });
  expect((await request.delete('/api/v1/models/mv-adapter/files')).ok()).toBe(true);

  await page.goto('/');
  await openGenerate(page);
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Prompt').fill(`A repaint kettle, ${testInfo.project.name} ${Date.now()}`);
  await dialog.getByRole('switch', { name: '3D model', exact: true }).check();
  await dialog
    .getByRole('group', { name: 'Projection' })
    .getByRole('button', { name: /^3D · every side/ })
    .click();

  // Chosen among the painters: no metal and roughness to offer, and a licence that allows
  // commercial use within its conditions.
  const painter = dialog.getByRole('group', { name: 'Painter' });
  await painter.getByRole('radio', { name: 'MV-Adapter (simulated)' }).check();
  await expect(dialog.getByRole('switch', { name: 'Metal and roughness too' })).toHaveCount(0);
  await expect(dialog.getByText(/MV-Adapter \(simulated\) paints the colours only/)).toBeVisible();
  await expect(painter.getByText('Commercial use: conditions apply')).toBeVisible();
  await expect(dialog.getByText('Then: 3D model, 3D repaint')).toBeVisible();
  const generate = dialog.getByRole('button', { name: 'Generate image' });
  await expect(generate).toBeDisabled();
  await expect(
    dialog.getByText(/MV-Adapter \(simulated\) is not on this computer yet: download it/),
  ).toBeVisible();
  await screenshot(page, testInfo, '46-repaint-mv-1-chosen');

  // Downloaded with no licence to accept first; the dialog sees it arrive. The worker may be busy
  // with another project's job for a moment.
  await expect
    .poll(async () => (await request.post('/api/v1/models/mv-adapter/download')).status(), {
      timeout: 20_000,
    })
    .toBe(202);
  await expect(generate).toBeEnabled({ timeout: 20_000 });
  const image = await created(page, () => generate.click());

  // The control plane makes the model, then repaints it with the model and its cut-out.
  const painted = await finishedRepaint(request, image.creation);
  expect(painted.params).toMatchObject({
    model: 'mv-adapter',
    source_model: expect.stringContaining('model'),
    source_picture: expect.stringContaining('cut_out'),
  });
  const shape = await request.get(`/api/v1/jobs/${painted.parent}`);
  expect(((await shape.json()) as Job).params).toMatchObject({ reproject: false });

  // The stage shows the picture that was asked for: the repaint is a version in the 3D model tab.
  await showSceneOnPhone(page);
  const tabs = stage.getByRole('group', { name: 'Creation stages' });
  await tabs.getByRole('button', { name: '3D model', exact: true }).click();
  const version = stage.getByRole('button', { name: /^\d Repainted$/ });
  await version.click();
  await expect(version).toHaveAttribute('aria-current', 'true');
  await expect(stage.getByText('3D model ready')).toBeVisible();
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
