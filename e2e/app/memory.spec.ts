import { expect, test } from '@playwright/test';
import type { SystemInfo } from '../../ui/src/lib/api/types';
import { expectNoHorizontalScroll, openGenerate, screenshot, watchForErrors } from './helpers';

test('memory shows detection, saves a budget, and moves an idle model', async ({
  page,
  request,
}, testInfo) => {
  const errors = watchForErrors(page);
  const original = (await (await request.get('/api/v1/system')).json()) as SystemInfo;
  const budgetUrl = '/api/v1/system/budget';
  const reset = await request.put(budgetUrl, { data: { budget: null } });
  expect(reset.ok()).toBe(true);
  try {
    await page.goto('/');
    const openMemory =
      testInfo.project.name === 'mobile'
        ? page.getByRole('button', { name: 'Memory', exact: true })
        : page.getByRole('button', { name: /^VRAM / });
    await openMemory.click();
    const memory = page.getByRole('dialog', { name: 'Memory' });
    await expect(memory.getByText('Simulated GPU')).toBeVisible();
    await expect(memory.getByRole('status')).toHaveText('Detected');
    await screenshot(page, testInfo, '32-memory-1-detected');

    await memory.getByLabel('VRAM budget (MiB)').fill('1000');
    await memory.getByLabel('RAM budget (MiB)', { exact: true }).fill('64000');
    await memory.getByRole('button', { name: 'Save budget' }).click();
    await expect(memory.getByRole('status')).toHaveText('Chosen');
    await page.keyboard.press('Escape');
    await expect(memory).toBeHidden();
    await expect(openMemory).toBeFocused();
    await openGenerate(page);
    const generate = page.getByRole('dialog', {
      name: 'Generate a new creation',
    });
    await generate.getByLabel('Prompt').fill('A memory panel test');
    await expect(
      generate.getByRole('button', { name: 'Model exceeds memory budget' }),
    ).toBeDisabled();
    await page.keyboard.press('Escape');

    await openMemory.click();
    await memory.getByLabel('VRAM budget (MiB)').fill('16000');
    await memory.getByRole('button', { name: 'Save budget' }).click();
    await expect
      .poll(async () => {
        const current = (await (await request.get('/api/v1/system')).json()) as SystemInfo;
        return current.budget?.vram_mb;
      })
      .toBe(16000);
    await memory.getByRole('button', { name: 'Close' }).click();
    await openGenerate(page);
    await generate.getByRole('button', { name: 'Generate image' }).click();
    await expect(
      page.getByRole('img', {
        name: 'Generated image for: A memory panel test',
      }),
    ).toBeVisible();

    await openMemory.click();
    const image = memory.getByRole('listitem', { name: 'image', exact: true });
    const park = image.getByRole('button', { name: 'Park' });
    const unload = image.getByRole('button', { name: 'Unload' });
    await expect(image.getByText('model on GPU', { exact: true })).toBeVisible();
    await park.click();
    await expect(image.getByText('model in RAM', { exact: true })).toBeVisible();
    await screenshot(page, testInfo, '32-memory-2-parked');
    await unload.click();
    await expect(image.getByText('model not loaded', { exact: true })).toBeVisible();
    await expect(unload).toBeDisabled();
    await memory.getByRole('button', { name: 'Use automatic budget' }).click();
    await expect(memory.getByRole('status')).toHaveText('Detected');
    await expectNoHorizontalScroll(page);
    expect(errors).toEqual([]);
  } finally {
    const restored = await request.put(budgetUrl, {
      data: {
        budget: original.budget_origin === 'chosen' ? original.budget : null,
      },
    });
    expect(restored.ok()).toBe(true);
  }
});
