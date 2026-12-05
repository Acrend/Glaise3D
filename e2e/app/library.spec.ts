// The library in demo mode: what was made is found again, opened, and deleted with what was
// made from it. Screenshots go to data/shots/app/<project>/ like those of the other tests.
import { expect, test } from '@playwright/test';
import { expectNoHorizontalScroll, screenshot, screenshotOf, watchForErrors } from './helpers';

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
  await page.getByLabel('Prompt').fill(prompt);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await expect(stage.getByRole('img', { name: `Generated image for: ${prompt}` })).toBeVisible();
  await stage.getByRole('button', { name: 'Make 3D model' }).click();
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
  const card = library.getByRole('button', { name: new RegExp(prompt) });
  await expect(card).toContainText('3D models: 1');
  await screenshot(page, testInfo, '21-library-search');
  await expectNoHorizontalScroll(page);

  // A reload stays on the library; a search with no answer says so.
  await page.reload();
  await expect(library).toBeVisible();
  await library.getByLabel('Search').fill(`${mark} that nothing matches`);
  await expect(library.getByText('Nothing matches this search.')).toBeVisible();
  await library.getByLabel('Search').fill(mark);
  await expect(library.getByText('Creations shown: 1')).toBeVisible();

  // Opening the creation goes back to the studio, on its model.
  await library.getByRole('button', { name: new RegExp(prompt) }).click();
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
  await expect(stage.getByText('Nothing selected')).toBeVisible();
  await expect(page.getByRole('region', { name: 'History' }).getByText(prompt)).toHaveCount(0);
  await screens.getByRole('link', { name: 'Library' }).click();
  await library.getByLabel('Search').fill(mark);
  await expect(library.getByText('Nothing matches this search.')).toBeVisible();

  expect(errors).toEqual([]);
});

test('the library opens from its address and speaks French', async ({ page }, testInfo) => {
  await page.goto('/#library');
  await expect(page.getByRole('region', { name: 'Library' })).toBeVisible();
  await screenshot(page, testInfo, '22-library');
  await page.getByRole('button', { name: 'Français' }).click();
  await expect(page.getByRole('region', { name: 'Bibliothèque' })).toBeVisible();
  await expect(page.getByRole('navigation', { name: 'Écrans' }).getByRole('link', { name: 'Atelier' })).toBeVisible();
  await screenshot(page, testInfo, '24-library-french');
  await expectNoHorizontalScroll(page);
});
