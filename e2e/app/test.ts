// The `test` of the files that also run in the window of the desktop application.
//
// In a browser (`task test:app`) it is Playwright's own. Under `task test:appimage`
// (playwright.desktop.config.ts) each test gets the window of a freshly started application as
// its `page`, and a `request` that talks to the control plane this window started. The
// configuration of those tests says so through GLAISE_WINDOW_TESTS.
import { test as inBrowser } from '@playwright/test';
import { appIsReady } from './wait-for-app';
import { interfaceShown, startWindow } from '../desktop/launch';

const inWindow = inBrowser.extend({
  page: async ({}, use) => {
    const { app, page } = await startWindow();
    const url = await interfaceShown(page);
    // What `task test:app` does once for its stack: wait for the six workers, and give the
    // simulated jobs a budget on a small machine.
    await appIsReady(url);
    // A window has no base address of its own: the tests write theirs from the root.
    const goto = page.goto.bind(page);
    page.goto = (address, options) => goto(new URL(address, url).href, options);
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    await use(page);
    await app.close();
  },

  // The window of the test must exist before its address is known: `page` first.
  request: async ({ page, playwright }, use) => {
    const request = await playwright.request.newContext({
      baseURL: new URL(page.url()).origin,
    });
    await use(request);
    await request.dispose();
  },
});

export const test = process.env.GLAISE_WINDOW_TESTS ? inWindow : inBrowser;
export { expect } from '@playwright/test';
