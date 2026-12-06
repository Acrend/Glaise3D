// A short tour of the site that checks what a visitor relies on (languages, diagrams, search)
// and leaves named screenshots in data/shots/site/<project>/. CI uploads them with every run:
// they are the visual evidence for a change to the site.
import { readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page, type TestInfo } from '@playwright/test';
import { basePath, shotsDir } from './site';

const decisionsDir = fileURLToPath(
  new URL('../../docs/src/content/docs/decisions/', import.meta.url),
);

async function screenshot(page: Page, testInfo: TestInfo, name: string, style?: string) {
  await page.screenshot({
    path: join(shotsDir, testInfo.project.name, `${name}.png`),
    fullPage: true,
    style,
  });
}

async function landingScreenshot(page: Page, testInfo: TestInfo, name: string) {
  // Full-page captures include screenshots and sections below the current viewport.
  await page.locator('img[loading="lazy"]').evaluateAll(async (images: HTMLImageElement[]) => {
    for (const image of images) image.loading = 'eager';
    await Promise.all(images.map((image) => image.decode()));
  });
  await page.evaluate(() => document.fonts.ready);
  await screenshot(
    page,
    testInfo,
    name,
    '.reveal-on-scroll .reveal { opacity: 1; transform: none; transition: none }',
  );
}

async function expectNoOverflow(page: Page) {
  const width = await page.evaluate(() => {
    const root = document.documentElement;
    return root.scrollWidth - root.clientWidth;
  });
  expect(width, 'horizontal overflow in pixels').toBe(0);
}

test('the landing presents the project in both languages and links to the guide', async ({
  page,
}, testInfo) => {
  const mobile = testInfo.project.name === 'mobile';
  if (mobile) await page.setViewportSize({ width: 360, height: 800 });
  await page.goto('');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page).toHaveTitle(/Glaise3D: from a sentence/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    'Shape anything. On your own GPU.',
  );
  if (mobile) await expectNoOverflow(page);
  await landingScreenshot(page, testInfo, '01-home');

  const header = page.getByRole('banner');
  await header.getByRole('link', { name: 'Français', exact: true }).click();
  await expect(page).toHaveURL(new URL(`${basePath}fr/`, page.url()).href);
  await expect(page.locator('html')).toHaveAttribute('lang', 'fr');
  await expect(page).toHaveTitle(/Glaise3D : de la phrase/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    'Sculptez vos idées. Sur votre GPU.',
  );
  if (mobile) await expectNoOverflow(page);
  await landingScreenshot(page, testInfo, '02-home-fr');

  await header.getByRole('link', { name: 'English', exact: true }).click();
  await expect(page).toHaveURL(new URL(basePath, page.url()).href);
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await header.getByRole('link', { name: 'Docs', exact: true }).click();
  await expect(page).toHaveURL(/\/guide\/what-is-glaise3d\/$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('What is Glaise3D?');
});

test('the VRAM slider updates the available jobs with keyboard and preset controls', async ({
  page,
}) => {
  await page.goto('');
  const slider = page.getByRole('slider', { name: 'VRAM in gigabytes' });
  const jobs = page.locator('#fits');
  await expect(slider).toHaveAttribute('aria-valuetext', '8 GB card');
  await expect(jobs.getByText('needs 12 GB')).toBeVisible();
  await expect(jobs.getByText('5 s, layers take turns')).toBeVisible();

  await slider.press('Home');
  await slider.press('ArrowRight');
  await expect(slider).toHaveAttribute('aria-valuetext', '12 GB card');
  await expect(jobs.getByText('9.4 GB peak')).toBeVisible();
  await expect(jobs.getByText('7 s', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: '32 GB', exact: true }).click();
  await expect(slider).toHaveAttribute('aria-valuetext', '32 GB card: the reference machine');
  await expect(jobs.getByText('3 s', { exact: true })).toBeVisible();
  await expect(jobs.getByText('needs 24 GB')).toBeHidden();
});

test.describe('landing with JavaScript off', () => {
  test.use({ javaScriptEnabled: false });

  test('shows the default budget, pipeline copy and both install commands', async ({ page }) => {
    await page.goto('');
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(page.getByText('8 GB card', { exact: true })).toBeVisible();
    await expect(page.getByText('5.1 GB peak', { exact: true })).toBeVisible();
    await expect(
      page.getByText('Make new versions without starting over.', { exact: false }),
    ).toBeVisible();
    await expect(
      page.getByText('docker compose -f compose.yaml -f compose.gpu.yaml up', { exact: false }),
    ).toBeVisible();
  });
});

test('the language menu switches a documentation page to French', async ({ page }) => {
  await page.goto('guide/roadmap/');
  // On a phone the menu sits in the navigation drawer.
  const drawer = page.getByRole('button', { name: 'Menu' });
  if (await drawer.isVisible()) await drawer.click();
  await page
    .locator('starlight-lang-select select:visible')
    .first()
    .selectOption({ label: 'Français' });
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
  await page.goto('guide/what-is-glaise3d/');
  await page.getByRole('button', { name: 'Search' }).click();
  await page.getByRole('dialog').getByRole('textbox', { name: 'Search' }).fill('release-please');
  const firstResult = page.getByRole('dialog').getByRole('link').first();
  await expect(firstResult).toBeVisible();
  await screenshot(page, testInfo, '08-search');
});
