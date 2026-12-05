// What the tests of the application share: screenshots as visual evidence, and two checks that
// every screen must pass.
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, type Locator, type Page, type TestInfo } from '@playwright/test';

export const shotsDir = fileURLToPath(new URL('../../data/shots/app/', import.meta.url));

/** How much of a page a screenshot keeps, from its top, in CSS pixels. */
const SHOT_HEIGHT = 2400;

/** Saves a named screenshot in data/shots/app/<project>/. CI uploads them with every run. */
export async function screenshot(page: Page, testInfo: TestInfo, name: string) {
  const directory = join(shotsDir, testInfo.project.name);
  mkdirSync(directory, { recursive: true });
  // The history grows with every test run on the same data: keep the top of the page, where
  // the tests look, so that a screenshot stays readable.
  const { width } = page.viewportSize()!;
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  await page.screenshot({
    path: join(directory, `${name}.png`),
    fullPage: true,
    clip: { x: 0, y: 0, width, height: Math.min(height, SHOT_HEIGHT) },
  });
}

/** Saves a screenshot of one part of the page, for what sits too low for `screenshot`. */
export async function screenshotOf(part: Locator, testInfo: TestInfo, name: string) {
  const directory = join(shotsDir, testInfo.project.name);
  mkdirSync(directory, { recursive: true });
  await part.screenshot({ path: join(directory, `${name}.png`) });
}

/** Collects what the page logs as an error or throws; a test ends by expecting none. */
export function watchForErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text());
  });
  page.on('pageerror', (error) => errors.push(String(error)));
  return errors;
}

export async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, 'the page must not scroll sideways').toBeLessThanOrEqual(0);
}
