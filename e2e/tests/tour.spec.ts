// A short tour of the site that checks what a visitor relies on (languages, diagrams, search)
// and leaves named screenshots in data/shots/site/<project>/. CI uploads them with every run:
// they are the visual evidence for a change to the site.
import { readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page, type TestInfo } from '@playwright/test';
import { shotsDir } from './site';

const decisionsDir = fileURLToPath(new URL('../../docs/src/content/docs/decisions/', import.meta.url));

async function screenshot(page: Page, testInfo: TestInfo, name: string) {
  await page.screenshot({ path: join(shotsDir, testInfo.project.name, `${name}.png`), fullPage: true });
}

test('the home page presents the project and switches to French', async ({ page }, testInfo) => {
  await page.goto('');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.getByRole('link', { name: 'What is Glaise3D?' })).toBeVisible();
  await screenshot(page, testInfo, '01-home');

  // The home page has no sidebar, so phones get no language menu there: the link must exist.
  await page.getByRole('main').getByRole('link', { name: 'Français', exact: true }).click();

  await expect(page).toHaveURL(/\/fr\/$/);
  await expect(page.locator('html')).toHaveAttribute('lang', 'fr');
  await expect(page.getByRole('link', { name: 'Feuille de route', exact: true })).toBeVisible();
  await screenshot(page, testInfo, '02-home-fr');

  await page.getByRole('main').getByRole('link', { name: 'English', exact: true }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
});

test('the language menu switches a documentation page to French', async ({ page }) => {
  await page.goto('guide/roadmap/');
  // On a phone the menu sits in the navigation drawer.
  const drawer = page.getByRole('button', { name: 'Menu' });
  if (await drawer.isVisible()) await drawer.click();
  await page.locator('starlight-lang-select select:visible').first().selectOption({ label: 'Français' });
  await expect(page).toHaveURL(/\/fr\/guide\/roadmap\/$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Feuille de route');
});

test('a French page links to the French version of an untranslated page', async ({ page }) => {
  await page.goto('fr/guide/roadmap/');
  await page.getByRole('link', { name: 'paliers de mémoire' }).click();
  await expect(page).toHaveURL(/\/fr\/guide\/hardware\/$/);
  await expect(page.locator('html')).toHaveAttribute('lang', 'fr');
});

test('guide pages render their tables and images', async ({ page }, testInfo) => {
  await page.goto('guide/what-is-glaise3d/');
  const image = page.getByRole('img', { name: /interface in simulation mode/ });
  await expect(image).toBeVisible();
  expect(await image.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
  await screenshot(page, testInfo, '03-what-is-glaise3d');

  await page.goto('guide/roadmap/');
  await expect(page.getByRole('cell', { name: '1.0.0' })).toBeVisible();
  await screenshot(page, testInfo, '04-roadmap');
});

test('architecture diagrams are drawn', async ({ page }, testInfo) => {
  await page.goto('architecture/overview/');
  // Each ```mermaid block becomes an SVG drawing in the browser.
  await expect(page.locator('pre.mermaid svg')).toHaveCount(2);
  await expect(page.locator('pre.mermaid svg').first()).toBeVisible();
  await screenshot(page, testInfo, '05-architecture-overview');

  await page.goto('contributing/ci-cd/');
  await expect(page.locator('pre.mermaid svg')).toHaveCount(1);
  await screenshot(page, testInfo, '06-ci-cd');
});

test('the decision records are listed with their status', async ({ page }, testInfo) => {
  await page.goto('decisions/');
  // One row per record file, plus the header: a record missing from the index fails here.
  const records = readdirSync(decisionsDir).filter((file) => /^\d{4}-.*\.md$/.test(file));
  await expect(page.getByRole('row')).toHaveCount(records.length + 1);
  await page.getByRole('table').getByRole('link', { name: '0005' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Rust control plane');
  await screenshot(page, testInfo, '07-decision-record');
});

test('search finds a page by its content', async ({ page }, testInfo) => {
  await page.goto('');
  await page.getByRole('button', { name: 'Search' }).click();
  await page.getByRole('dialog').getByRole('textbox', { name: 'Search' }).fill('release-please');
  const firstResult = page.getByRole('dialog').getByRole('link').first();
  await expect(firstResult).toBeVisible();
  await screenshot(page, testInfo, '08-search');
});
