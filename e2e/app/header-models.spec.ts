import { expect, test } from '@playwright/test';
import { screenshot } from './helpers';

test('the chip of a stage in the header chooses its model', async ({ page }, testInfo) => {
  await page.goto('/');
  const workers = page.getByRole('list', { name: 'Workers' });
  const chip = workers.getByRole('button', { name: /^3D:/ });
  const openModels = page.getByRole('banner').getByRole('button', { name: 'Models', exact: true });

  if (testInfo.project.name === 'mobile') {
    // A phone only reads the list of workers aloud: its chips are no tab stops, and the Models
    // button of the header is where a model is chosen.
    await expect(chip).toHaveAttribute('tabindex', '-1');
    await expect(openModels).toBeVisible();
    return;
  }

  await expect(chip).toBeVisible();
  await chip.click();

  const menu = page.getByRole('menu', { name: 'Model for new 3D jobs' });
  await expect(menu).toBeVisible();
  // Every 3D model of the worker is listed, and one of them is the chosen one.
  const options = menu.getByRole('menuitemradio');
  await expect(options.first()).toBeVisible();
  expect(await options.count()).toBeGreaterThan(1);
  await expect(menu.getByRole('menuitemradio', { checked: true })).toHaveCount(1);
  await screenshot(page, testInfo, '43-header-models-1-menu');

  // Another model becomes the one of the stage, for the Models window too.
  const other = menu.getByRole('menuitemradio', { checked: false }).first();
  const title = (await other.locator('.option-name').textContent())!.trim();
  await other.click();
  await expect(menu).toBeHidden();
  await expect(chip).toHaveAccessibleName(new RegExp(`^3D: ${escape(title)},`));
  await chip.click();
  await expect(menu.getByRole('menuitemradio', { checked: true })).toContainText(title);

  // Escape closes it and gives the focus back to the chip.
  await page.keyboard.press('Escape');
  await expect(menu).toBeHidden();
  await expect(chip).toBeFocused();

  // Tab and Shift+Tab go on from the chip, not from the end of the page.
  for (const key of ['Tab', 'Shift+Tab']) {
    await chip.focus();
    await page.keyboard.press('ArrowDown');
    await expect(menu.getByRole('menuitemradio').first()).toBeFocused();
    await page.keyboard.press(key);
    await expect(menu).toBeHidden();
    await expect(chip).not.toBeFocused();
    await expect(page.getByRole('banner').locator(':focus')).toHaveCount(1);
  }

  // The last item opens the Models window, which shows the same choice and gives the focus
  // back to the chip when it closes.
  await chip.click();
  await menu.getByRole('menuitem', { name: 'Download and manage the models' }).click();
  const models = page.getByRole('dialog', { name: 'Models' });
  await expect(models).toBeVisible();
  await expect(models.getByRole('radio', { name: `Use for 3D model — ${title}` })).toBeChecked();
  await screenshot(page, testInfo, '43-header-models-2-models');
  await page.keyboard.press('Escape');
  await expect(models).toBeHidden();
  await expect(chip).toBeFocused();
});

function escape(text: string) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}
