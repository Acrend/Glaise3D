// The narrowest phone the interface supports, 320 px wide: no card may be pushed out sideways by
// the width of its content (a nowrap chip label, the longest option of a select).
import { expect, test, type Locator } from '@playwright/test';
import {
  expectNoHorizontalScroll,
  openGenerate,
  screenshot,
  showEdit,
  watchForErrors,
} from './helpers';

test.use({ viewport: { width: 320, height: 800 } });

async function expectNoSidewaysScroll(part: Locator, name: string) {
  const overflow = await part.evaluate((element) => element.scrollWidth - element.clientWidth);
  expect(overflow, `${name} must not scroll sideways`).toBeLessThanOrEqual(0);
}

test('the preset rows and menus stay inside their cards at 320 px', async ({ page }, testInfo) => {
  const errors = watchForErrors(page);
  const stage = page.getByRole('region', { name: 'Result' });

  await page.goto('/');
  await openGenerate(page);
  const generate = page.getByRole('dialog', { name: 'Generate a new creation' });
  await expect(generate).toBeVisible();
  // The prompt suggestions are a row of chips with long labels.
  await expectNoSidewaysScroll(generate.locator('.gen-body'), 'the Generate window');
  await screenshot(page, testInfo, '45-narrow-1-generate');

  await generate.getByLabel('Prompt').fill(`A narrow teapot, ${testInfo.project.name} ${Date.now()}`);
  await generate.getByRole('button', { name: 'Generate image' }).click();
  await stage.getByRole('button', { name: 'Make 3D model' }).click();
  await expect(stage.getByText('3D model ready')).toBeVisible();

  // The preset menu of "Export again" holds "All-round: 500k triangles, 4K textures".
  const edit = await showEdit(page);
  await expect(edit.getByRole('form', { name: 'Export again' })).toBeVisible();
  await expectNoSidewaysScroll(edit.locator('.panel-scroll'), 'the Edit panel');
  await edit.getByRole('form', { name: 'Export again' }).scrollIntoViewIfNeeded();
  await screenshot(page, testInfo, '45-narrow-2-export-again');
  await expectNoHorizontalScroll(page);
  expect(errors).toEqual([]);
});
