// The head topology study, experimental: from a finished 3D model, three jobs make an editable
// all-quad mesh of the head (the preparation, the drawings over its renders, the build). The
// result is a study of its own under the model, which stays as it was: the quad mesh with the
// edges of its polygons and its verified loops, the facts of its report, the contour drawings
// with the ring windows, and the rings, each of which can be switched off or on, and moved,
// resized and turned on its drawing, before the mesh is built again from the same drawings. A
// refused build opens on its windows, and the head can be drawn again. Screenshots go to
// data/shots/app/<project>/.
import { expect, test, type Page } from '@playwright/test';
import type { Job } from '../../ui/src/lib/api/types';
import {
  expectNoHorizontalScroll,
  makeModelFromStage,
  openGenerate,
  screenshot,
  screenshotOf,
  showEdit,
  showSceneOnPhone,
  watchForErrors,
} from './helpers';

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

test('a head topology study is made from a model, read, corrected and built again', async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(180_000);
  const errors = watchForErrors(page);
  const stage = page.getByRole('region', { name: 'Result' });

  await page.goto('/');
  await openGenerate(page);
  await page
    .getByLabel('Prompt')
    .fill(`A bust for a head study, ${testInfo.project.name} ${Date.now()}`);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await makeModelFromStage(page, stage);
  await expect(stage.getByText('3D model ready')).toBeVisible({
    timeout: 15_000,
  });

  // The entry point sits with the other actions on a model, marked experimental.
  const edit = await showEdit(page);
  const form = edit.getByRole('form', { name: 'Head topology study' });
  await expect(form.getByText('Experimental')).toBeVisible();
  await expect(form.getByText(/The model is not changed/)).toBeVisible();
  await form.scrollIntoViewIfNeeded();
  await screenshotOf(form, testInfo, '48-topology-1-offer');
  const prepare = await created(page, () =>
    form.getByRole('button', { name: 'Study the head' }).click(),
  );
  expect(prepare.task).toBe('shape.topology_prepare');
  expect(prepare.params).toMatchObject({
    model: expect.stringMatching(/model\.glb$/),
  });
  expect(prepare.then[0]).toMatchObject({
    task: 'image.topology',
    param: 'topology',
  });

  // The three steps run one after the other; the study then shows its mesh.
  await showSceneOnPhone(page);
  const study = stage.getByRole('region', { name: 'Head topology study' });
  await expect(study).toBeVisible();
  const download = study.getByRole('link', { name: 'Download the OBJ' });
  await expect(download).toBeVisible({ timeout: 45_000 });
  await expect(study.getByRole('img', { name: /Quad mesh of the head/ })).toBeVisible();
  const steps = study.getByRole('listitem').filter({ hasText: /^Head study|^Build/ });
  await expect(steps).toHaveText([
    /Head study: preparation.*Done/,
    /Head study: drawings.*Done/,
    /Build 1.*Done/,
  ]);

  // The facts of the report: the counts, the checks, the rings and the warning.
  const fact = (label: string) => study.locator('dt').filter({ hasText: label }).locator('+ dd');
  await expect(fact('Quads')).toHaveText('720');
  await expect(fact('Verified loops')).toHaveText('10');
  await expect(fact('Distance to the model')).toHaveText(/‰ of its height/);
  await expect(study.getByText('Checks passed')).toBeVisible();
  const checks = study.getByRole('list', { name: 'Checks of the mesh' });
  await expect(checks.getByRole('listitem')).toHaveCount(6);
  const rings = study.getByRole('region', { name: 'Rings round the features' });
  await expect(rings.getByRole('switch')).toHaveCount(7);
  await expect(rings.getByRole('switch', { name: 'Mouth' })).not.toBeChecked();
  await expect(rings.getByRole('switch', { name: 'Left eye' })).toBeChecked();
  await expect(rings.getByText('mouth: no clear contour was drawn')).toBeVisible();
  const drawings = study.getByRole('region', { name: 'Contour drawings' });
  await expect(drawings.getByRole('img')).toHaveCount(3);

  // The OBJ is the mesh itself: quads only, the faces numbered from 1.
  const obj = await (await request.get((await download.getAttribute('href'))!)).text();
  const faces = obj.split('\n').filter((line) => line.startsWith('f '));
  expect(faces).toHaveLength(720);
  expect(faces.every((line) => line.trim().split(/\s+/).length === 5)).toBe(true);

  // The loops can be hidden and shown again.
  const loops = study.getByRole('button', { name: 'Loops' });
  await expect(loops).toHaveAttribute('aria-pressed', 'true');
  await loops.click();
  await expect(loops).toHaveAttribute('aria-pressed', 'false');
  await loops.click();
  await screenshot(page, testInfo, '48-topology-2-result');

  // The correction: the left eye switched off, the mouth on, then built again on the CPU from
  // the same drawings, with the rings as the build takes them.
  const rebuild = rings.getByRole('button', { name: 'Build again' });
  await expect(rebuild).toBeDisabled();
  await rings.getByRole('switch', { name: 'Left eye' }).uncheck();
  await rings.getByRole('switch', { name: 'Mouth' }).check();
  await expect(rebuild).toBeEnabled();
  await rings.scrollIntoViewIfNeeded();
  await screenshotOf(rings, testInfo, '48-topology-3-rings');
  const again = await created(page, () => rebuild.click());
  expect(again.task).toBe('shape.topology_build');
  const sent = (again.params as { rings: Record<string, unknown>[] }).rings;
  expect(sent).toHaveLength(7);
  expect(sent.find((ring) => ring.name === 'left eye')).toMatchObject({
    disabled: true,
  });
  expect(sent.find((ring) => ring.name === 'mouth')).toMatchObject({
    disabled: false,
  });
  expect(sent.every((ring) => !('confidence' in ring) && !('loops' in ring))).toBe(true);

  await expect(study.getByRole('button', { name: 'Build 2' })).toHaveAttribute(
    'aria-current',
    'true',
    { timeout: 30_000 },
  );
  await expect(fact('Verified loops')).toHaveText('9', { timeout: 30_000 });
  await expect(rings.getByRole('switch', { name: 'Left eye' })).not.toBeChecked();
  await expect(rings.getByText('left eye: its ring was switched off')).toBeVisible();
  await screenshot(page, testInfo, '48-topology-4-rebuilt');

  // The window of the right eye, corrected on its drawing: dragged, then set with a slider.
  await rings.getByRole('button', { name: 'Adjust: Right eye' }).click();
  const editor = study.getByRole('img', { name: /^Right eye: the window of the ring/ });
  await expect(editor).toBeVisible();
  const across = rings.getByRole('spinbutton', { name: 'Position across, exact value' });
  const down = rings.getByRole('spinbutton', { name: 'Position down, exact value' });
  await expect(across).toHaveValue('609');
  await editor.scrollIntoViewIfNeeded();
  const box = (await editor.locator('[data-grip="move"]').boundingBox())!;
  const middle = [box.x + box.width / 2, box.y + box.height / 2] as const;
  await page.mouse.move(...middle);
  await page.mouse.down();
  await page.mouse.move(middle[0] + 10, middle[1] - 6, { steps: 4 });
  await page.mouse.up();
  await expect.poll(async () => Number(await across.inputValue())).toBeGreaterThan(609);
  expect(Number(await down.inputValue())).toBeLessThan(465);
  const width = rings.getByRole('spinbutton', { name: 'Half-width, exact value' });
  await width.fill('40.5');
  await width.press('Enter');
  await screenshot(page, testInfo, '48-topology-5-adjust');
  // What was changed can be undone, for this ring alone.
  await rings.getByRole('button', { name: 'Undo the changes to this ring' }).click();
  await expect(across).toHaveValue('609');
  await expect(width).toHaveValue('46');

  // A window out of the model gives no mesh: the study says why and opens on the windows.
  await across.fill('1020');
  await across.press('Enter');
  const refused = await created(page, () => rebuild.click());
  expect(
    (refused.params as { rings: { name: string; centre: number[] }[] }).rings.find(
      (ring) => ring.name === 'right eye',
    )?.centre,
  ).toEqual([1020, 465]);
  await expect(
    study.getByText(/view 6: the window of the right eye leaves the model/),
  ).toBeVisible({ timeout: 30_000 });
  await expect(study.getByRole('button', { name: /^Build 3.*Refused/ })).toBeVisible();
  await expect(study.getByRole('link', { name: 'Download the OBJ' })).toHaveCount(0);
  await expect(study.getByRole('img', { name: /the window of the ring on its drawing/ })).toBeVisible();
  await screenshot(page, testInfo, '48-topology-6-refused');

  // The head drawn again, with a seed of its own, gives a new build of the same study.
  const redrawn = await created(page, () =>
    study.getByRole('button', { name: 'Draw again' }).click(),
  );
  expect(redrawn.task).toBe('image.topology');
  expect(redrawn.parent).toBe(prepare.id);
  expect(redrawn.params).toMatchObject({ seed: expect.any(Number) });
  await expect(study.getByRole('button', { name: 'Build 4' })).toHaveAttribute(
    'aria-current',
    'true',
    { timeout: 45_000 },
  );
  await expect(download).toBeVisible({ timeout: 30_000 });

  // Back to the model: untouched, with its study listed under it.
  await study.getByRole('button', { name: 'Open the model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible();
  const studies = stage.getByRole('region', { name: 'Head topology studies' });
  await expect(studies.getByRole('button', { name: /Study 1.*720 quads/ })).toBeVisible();
  await screenshot(page, testInfo, '48-topology-7-model');

  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});
