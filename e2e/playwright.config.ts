import { defineConfig, devices } from '@playwright/test';

// The tests run against the built documentation site (docs/dist), served locally under the
// same base path as on GitHub Pages. Build it first: `task docs:build` (or run `task test:site`).
const port = Number(process.env.SITE_PORT || 4173);
const base = (process.env.DOCS_BASE || '/Glaise3D').replace(/\/$/, '');
const siteUrl = `http://127.0.0.1:${port}${base}/`;

export default defineConfig({
  testDir: './tests',
  // Everything the tests write goes under data/, which git ignores.
  outputDir: '../data/playwright/results',
  reporter: [['list'], ['html', { outputFolder: '../data/playwright/report', open: 'never' }]],
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  use: {
    baseURL: siteUrl,
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
  webServer: {
    command: 'node serve-site.mjs',
    url: siteUrl,
    reuseExistingServer: false,
    stdout: 'ignore',
  },
});
