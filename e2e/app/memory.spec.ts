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
  const detected = (await reset.json()) as SystemInfo;
  const budget = async () =>
    ((await (await request.get('/api/v1/system')).json()) as SystemInfo).budget;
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

    const vram = memory.getByRole('slider', { name: 'Limit for Glaise (VRAM)' });
    const ram = memory.getByRole('slider', { name: 'Limit for Glaise (RAM)' });
    await vram.press('Home');
    await expect(memory.getByRole('status')).toHaveText('Chosen');
    await expect(ram).toHaveAttribute('aria-disabled', 'false');
    await ram.press('ArrowLeft');
    await expect.poll(budget).toEqual({
      vram_mb: 0,
      ram_mb: detected.budget!.ram_mb - 1024,
    });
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
    await vram.press('End');
    await expect.poll(async () => (await budget())?.vram_mb).toBe(detected.hardware?.vram_total_mb);
    await memory.getByRole('button', { name: 'Close' }).click();
    await openGenerate(page);
    await generate.getByRole('button', { name: 'Generate image' }).click();
    await expect(
      page.getByRole('img', {
        name: 'Generated image for: A memory panel test',
      }),
    ).toBeVisible();

    await openMemory.click();
    const imageIn = (list: string) =>
      memory
        .getByRole('list', { name: list, exact: true })
        .getByRole('listitem', { name: 'image', exact: true });
    const gpuImage = imageIn('In VRAM');
    const ramImage = imageIn('In RAM');
    const diskImage = imageIn('On disk only');
    const park = gpuImage.getByRole('button', { name: 'Park in RAM' });
    const unload = ramImage.getByRole('button', { name: 'Unload' });
    await expect(gpuImage).toBeVisible();
    await park.click();
    await expect(ramImage).toBeVisible();
    await screenshot(page, testInfo, '32-memory-2-parked');
    await unload.click();
    await expect(diskImage).toBeVisible();
    await expect(diskImage.getByRole('button')).toHaveCount(0);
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

test('the exact field saves a typed figure, and nothing when the user only moves through it', async ({
  page,
  request,
}, testInfo) => {
  const errors = watchForErrors(page);
  const original = (await (await request.get('/api/v1/system')).json()) as SystemInfo;
  const budgetUrl = '/api/v1/system/budget';
  const detected = (await (await request.put(budgetUrl, { data: { budget: null } })).json()) as SystemInfo;
  const budget = async () =>
    ((await (await request.get('/api/v1/system')).json()) as SystemInfo).budget;
  // A RAM budget off the 1 GiB grid of the field: the field shows it rounded, and saving that
  // rounded copy on blur was the bug.
  const gib = Math.floor(detected.budget!.ram_mb / 1024);
  const offGrid = { vram_mb: detected.budget!.vram_mb, ram_mb: gib * 1024 - 300 };
  const chosen = await request.put(budgetUrl, { data: { budget: offGrid } });
  expect(chosen.ok()).toBe(true);
  const saves: string[] = [];
  page.on('request', (sent) => {
    if (sent.method() === 'PUT' && sent.url().endsWith(budgetUrl)) saves.push(sent.postData() ?? '');
  });
  try {
    await page.goto('/');
    const openMemory =
      testInfo.project.name === 'mobile'
        ? page.getByRole('button', { name: 'Memory', exact: true })
        : page.getByRole('button', { name: /^VRAM / });
    await openMemory.click();
    const memory = page.getByRole('dialog', { name: 'Memory' });
    await expect(memory.getByRole('status')).toHaveText('Chosen');
    const exact = memory.getByLabel('Exact limit for Glaise (RAM)');

    await exact.focus();
    await page.keyboard.press('Tab');
    await exact.focus();
    await exact.press('Enter');
    expect(saves).toEqual([]);
    expect(await budget()).toEqual(offGrid);

    await exact.fill(String(gib - 2));
    await exact.press('Enter');
    await expect.poll(async () => (await budget())?.ram_mb).toBe((gib - 2) * 1024);

    await exact.fill(String(gib - 3));
    await page.keyboard.press('Tab');
    await expect.poll(async () => (await budget())?.ram_mb).toBe((gib - 3) * 1024);
    expect(saves).toHaveLength(2);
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
