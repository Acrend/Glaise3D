// The library in demo mode: what was made is found again, opened, and deleted with what was
// made from it. Screenshots go to data/shots/app/<project>/ like those of the other tests.
import type { APIRequestContext } from '@playwright/test';
import { expect, test } from './test';
import {
  expectNoHorizontalScroll,
  expectWholeChipNames,
  orangePng,
  screenshot,
  screenshotOf,
  watchForErrors,
  openGenerate,
  showHistory,
  switchLanguage,
  makeModelFromStage,
} from './helpers';

test('a creation is found in the library, opened, and deleted piece by piece', async ({ page }, testInfo) => {
  const errors = watchForErrors(page);

  // The database of the demo outlives a test run: a prompt of its own tells this creation apart.
  const mark = `${testInfo.project.name}${Date.now()}`;
  const prompt = `A library teapot ${mark}`;
  const stage = page.getByRole('region', { name: 'Result' });
  const line = page.getByRole('region', { name: 'In this creation' });
  const library = page.getByRole('region', { name: 'Library' });
  const screens = page.getByRole('navigation', { name: 'Screens' });

  // A picture and a 3D model of it.
  await page.goto('/');
  await openGenerate(page);
  await page.getByLabel('Prompt').fill(prompt);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await expect(stage.getByRole('img', { name: `Generated image for: ${prompt}` })).toBeVisible();
  await makeModelFromStage(page, stage);
  await expect(stage.getByText('3D model ready')).toBeVisible();

  // The studio shows the line of the creation: the picture, then the model made from it.
  await expect(line.getByRole('listitem')).toHaveCount(2);
  await expect(line.getByRole('button', { name: /3D model/ })).toHaveAttribute('aria-current', 'true');
  await screenshotOf(line, testInfo, '20-creation-line');
  await line.getByRole('button', { name: /Image/ }).click();
  await expect(stage.getByRole('img', { name: `Generated image for: ${prompt}` })).toBeVisible();

  // The library finds it by a word of its prompt, whatever the case.
  await screens.getByRole('link', { name: 'Library' }).click();
  await expect(page).toHaveURL(/#library$/);
  await library.getByLabel('Search').fill(mark.toUpperCase());
  await expect(library.getByText('Creations shown: 1')).toBeVisible();
  const card = library.getByRole('button', { name: prompt, exact: true });
  await expect(card).toContainText('3D models: 1');
  await screenshot(page, testInfo, '21-library-search');
  await expectNoHorizontalScroll(page);

  // A reload stays on the library; a search with no answer says so.
  await page.reload();
  await expect(library).toBeVisible();
  await library.getByLabel('Search').fill(`${mark} that nothing matches`);
  await expect(library.getByText('Nothing matches what is asked.')).toBeVisible();
  await library.getByLabel('Search').fill(mark);
  await expect(library.getByText('Creations shown: 1')).toBeVisible();

  // Opening the creation goes back to the studio, on its model.
  await library.getByRole('button', { name: prompt, exact: true }).click();
  await expect(page).toHaveURL(/#studio$/);
  await expect(stage.getByText('3D model ready')).toBeVisible();
  await expect(line.getByRole('listitem')).toHaveCount(2);

  // Deleting asks first, and "Keep" changes nothing.
  await line.getByRole('button', { name: 'Delete' }).click();
  await expect(line.getByRole('button', { name: 'Keep' })).toBeFocused();
  await screenshotOf(line, testInfo, '23-delete-question');
  await line.getByRole('button', { name: 'Keep' }).click();
  await expect(line.getByRole('listitem')).toHaveCount(2);

  // Deleting the model leaves the picture, which is shown in its place.
  await line.getByRole('button', { name: 'Delete' }).click();
  await line.getByRole('button', { name: 'Delete for good' }).click();
  await expect(line.getByRole('listitem')).toHaveCount(1);
  await expect(stage.getByRole('img', { name: `Generated image for: ${prompt}` })).toBeVisible();

  // Deleting the picture deletes the creation: nothing is selected, the library has lost it.
  await line.getByRole('button', { name: 'Delete' }).click();
  await line.getByRole('button', { name: 'Delete for good' }).click();
  await expect(stage.getByRole('heading', { name: 'From idea to object' })).toBeVisible();
  await showHistory(page);
  await expect(page.getByRole('region', { name: 'History' }).getByText(prompt)).toHaveCount(0);
  await screens.getByRole('link', { name: 'Library' }).click();
  await library.getByLabel('Search').fill(mark);
  await expect(library.getByText('Nothing matches what is asked.')).toBeVisible();

  expect(errors).toEqual([]);
});

/** Queues a job through the API and waits for its result: faster than the screens for a set-up. */
async function finished(request: APIRequestContext, task: string, params: object) {
  const created = await (await request.post('/api/v1/jobs', { data: { task, params } })).json();
  await expect
    .poll(async () => (await (await request.get(`/api/v1/jobs/${created.id}`)).json()).state)
    .toBe('succeeded');
  return (await request.get(`/api/v1/jobs/${created.id}`)).json();
}

test('the library is narrowed by its filters and follows the chosen order', async ({
  page,
  request,
}, testInfo) => {
  const errors = watchForErrors(page);
  const mark = `${testInfo.project.name}${Date.now()}`;
  const generated = `A filtered kettle ${mark}`;
  const brought = `filtered-${mark}.png`;

  // A generated picture with a 3D model, then a brought picture with none.
  const picture = await finished(request, 'image.generate', {
    prompt: generated,
  });
  await finished(request, 'shape.generate', {
    image: picture.result.artefacts[0].path,
  });
  const imported = await request.post(`/api/v1/imports/image?name=${brought}`, {
    data: orangePng(),
    headers: { 'content-type': 'application/octet-stream' },
  });
  expect(imported.status()).toBe(201);

  const library = page.getByRole('region', { name: 'Library' });
  const cards = library.getByRole('listitem');
  await page.goto('/#library');
  await library.getByLabel('Search').fill(mark);
  await expect(library.getByText('Creations shown: 2')).toBeVisible();

  // Latest activity first by default: the brought picture came last.
  await expect(cards.first()).toContainText(brought);
  await library.getByLabel('Order').selectOption({ label: 'Oldest first' });
  await expect(cards.first()).toContainText(generated);
  await library.getByLabel('Order').selectOption({ label: 'Newest first' });
  await expect(cards.first()).toContainText(brought);

  const pictures = library.getByRole('group', { name: 'Pictures' });
  const models = library.getByRole('group', { name: '3D models' });

  // Where the picture came from.
  await pictures.getByRole('button', { name: 'Brought by you', exact: true }).click();
  await expect(library.getByText('Creations shown: 1')).toBeVisible();
  await expect(cards.first()).toContainText(brought);
  // A picture without a 3D model carries no "3D models: 0" tag.
  await expect(cards.first()).not.toContainText('3D models');
  await screenshot(page, testInfo, '25-library-filtered');
  await expectNoHorizontalScroll(page);
  await pictures.getByRole('button', { name: 'Generated', exact: true }).click();
  await expect(cards.first()).toContainText(generated);

  // Filters add up: a generated picture without a 3D model, there is none here.
  await models.getByRole('button', { name: 'Without a 3D model', exact: true }).click();
  await expect(library.getByText('Nothing matches what is asked.')).toBeVisible();
  await pictures.getByRole('button', { name: 'Any origin', exact: true }).click();
  await expect(cards.first()).toContainText(brought);
  await models.getByRole('button', { name: 'With a 3D model', exact: true }).click();
  await expect(library.getByText('Creations shown: 1')).toBeVisible();
  await expect(cards.first()).toContainText(generated);

  // A view follows what happens: the brought picture joins it when its first model is done.
  const file = (await imported.json()).result.artefacts[0].path;
  await finished(request, 'shape.generate', { image: file });
  await expect(library.getByText('Creations shown: 2')).toBeVisible();

  expect(errors).toEqual([]);
});

test('the library opens from its address and speaks French', async ({ page }, testInfo) => {
  await page.goto('/#library');
  await expect(page.getByRole('region', { name: 'Library' })).toBeVisible();
  await screenshot(page, testInfo, '22-library');
  await switchLanguage(page, 'Français');
  await expect(page.getByRole('region', { name: 'Bibliothèque' })).toBeVisible();
  await expect(
    page.getByRole('navigation', { name: 'Écrans' }).getByRole('link', { name: 'Atelier' }),
  ).toBeVisible();
  await screenshot(page, testInfo, '24-library-french');
  await expectNoHorizontalScroll(page);
  await expectWholeChipNames(page);
});
