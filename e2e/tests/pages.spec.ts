// One test per page of the built site. A page passes when it loads without a browser error,
// fits the viewport, and every internal link it contains points to something that exists.
// External links are checked separately, on a schedule (`task lint:links:external`).
import { existsSync } from 'node:fs';
import { expect, test } from '@playwright/test';
import { anchorsOf, basePath, fileForPath, listPages } from './site';

// Include both home routes even if a build stops generating one of them.
for (const path of new Set(['', 'fr/', ...listPages()])) {
  test(`/${path} loads cleanly and its internal links resolve`, async ({ page }) => {
    const browserErrors: string[] = [];
    page.on('pageerror', (error) => browserErrors.push(`exception: ${error.message}`));
    page.on('console', (message) => {
      if (message.type() === 'error') browserErrors.push(`console: ${message.text()}`);
    });
    page.on('response', (response) => {
      if (response.status() >= 400)
        browserErrors.push(`HTTP ${response.status()}: ${response.url()}`);
    });

    const response = await page.goto(path, { waitUntil: 'networkidle' });
    expect(response?.ok()).toBe(true);

    await expect(page).toHaveTitle(/Glaise3D/);
    await expect(page.locator('h1')).toBeVisible();

    // Internal links: same origin, inside the base path, existing target, existing fragment.
    const hrefs = await page
      .locator('a[href]')
      .evaluateAll((links) => links.map((link) => (link as HTMLAnchorElement).href));
    const origin = new URL(page.url()).origin;
    const broken: string[] = [];
    for (const href of new Set(hrefs)) {
      const url = new URL(href);
      if (url.origin !== origin) continue;
      const file = fileForPath(url.pathname);
      if (!file || !existsSync(file)) {
        broken.push(`${href} (no such page under ${basePath})`);
      } else if (url.hash.length > 1 && file.endsWith('.html')) {
        const fragment = decodeURIComponent(url.hash.slice(1));
        if (!anchorsOf(file).has(fragment)) broken.push(`${href} (no such anchor)`);
      }
    }
    expect(broken, 'broken internal links').toEqual([]);

    // A page wider than the viewport means something overflows, usually on a phone.
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, 'horizontal overflow in pixels').toBeLessThanOrEqual(1);

    expect(browserErrors, 'errors reported by the browser').toEqual([]);
  });
}

test('an unknown address answers with the 404 page', async ({ page }) => {
  const response = await page.goto('this-page-does-not-exist/');
  expect(response?.status()).toBe(404);
  await expect(page.locator('h1')).toBeVisible();
});
