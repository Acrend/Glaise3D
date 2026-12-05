// Quality review: a simulated judge marks a picture, and the mark follows the picture around.
// Named screenshots go to data/shots/app/<project>/.
import { expect, test } from '@playwright/test';
import { expectNoHorizontalScroll, screenshot, watchForErrors } from './helpers';

test('a picture is reviewed, and its mark follows it into the library', async ({ page }, testInfo) => {
  const errors = watchForErrors(page);
  const prompt = `A reviewed teapot, ${testInfo.project.name} ${Date.now()}`;
  const stage = page.getByRole('region', { name: 'Result' });
  const line = page.getByRole('region', { name: 'In this creation' });

  await page.goto('/');
  await page.getByLabel('Prompt').fill(prompt);
  await page.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Review this picture' }).click();

  // The review is the selected job: a mark, a verdict in a word, defects and criteria.
  await expect(stage.getByText('Picture review')).toBeVisible();
  await expect(stage.getByText('Overall mark')).toBeVisible();
  await expect(stage.getByText(/^(Good|To look at|Poor)$/)).toBeVisible();
  await expect(stage.getByRole('heading', { name: 'Defects' })).toBeVisible();
  for (const criterion of [
    'Anatomy',
    'Structure of the object',
    'Sharpness and artefacts',
    'Fidelity to the request',
    'Ready for 3D',
  ]) {
    await expect(stage.getByText(criterion, { exact: true })).toBeVisible();
  }
  await expect(stage.getByText(/nothing is hidden or discarded/)).toBeVisible();
  await expect(line.getByRole('button', { name: /Picture review \d+ \/ 100/ })).toBeVisible();
  await screenshot(page, testInfo, '27-review-1-done');
  await expectNoHorizontalScroll(page);

  // Back on the picture, the mark is there with the way to the review.
  await stage.getByRole('button', { name: 'Back to the picture' }).click();
  await expect(stage.getByRole('img', { name: `Generated image for: ${prompt}` })).toBeVisible();
  await expect(stage.getByText(/Latest review: \d+ \/ 100/)).toBeVisible();
  await expect(stage.getByRole('button', { name: 'Review it again' })).toBeVisible();
  await screenshot(page, testInfo, '27-review-2-picture');
  await stage.getByRole('button', { name: 'Read the review' }).click();
  await expect(stage.getByText('Overall mark')).toBeVisible();

  await page.getByRole('button', { name: 'Français' }).click();
  const result = page.getByRole('region', { name: 'Résultat' });
  await expect(result.getByText('Note d’ensemble')).toBeVisible();
  await expect(result.getByText('Exploitable en 3D')).toBeVisible();
  await screenshot(page, testInfo, '27-review-3-french');
  await page.getByRole('button', { name: 'English' }).click();

  // The library shows the mark on the card, and opens the creation on its picture.
  await page.goto('/#library');
  const library = page.getByRole('region', { name: 'Library' });
  await library.getByLabel('Search').fill(prompt);
  const card = library.getByRole('listitem').first();
  await expect(card).toContainText(/Mark: \d+ \/ 100/);
  // Asked for, the reviewed pictures come first; the search still holds this one alone.
  await library.getByLabel('Order').selectOption({ label: 'Best mark first' });
  await expect(library.getByText('Creations shown: 1')).toBeVisible();
  await expect(card).toContainText(prompt);
  await screenshot(page, testInfo, '27-review-4-library');
  await card.getByRole('button').click();
  await expect(stage.getByRole('img', { name: `Generated image for: ${prompt}` })).toBeVisible();

  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});
