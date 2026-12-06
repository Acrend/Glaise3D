import { defineConfig, devices } from '@playwright/test';

// The tests run against the application in demo mode, started by `task test:app` (compose.yaml):
// the real control plane and interface, with simulated workers.
const appUrl = process.env.APP_URL || 'http://localhost:7900';

export default defineConfig({
  testDir: './app',
  // Everything the tests write goes under data/, which git ignores.
  outputDir: '../data/playwright/app-results',
  reporter: [['list'], ['html', { outputFolder: '../data/playwright/app-report', open: 'never' }]],
  // The demo has one simulated GPU: jobs wait for each other. Tests that create jobs therefore
  // run one after the other, or they would only measure the queue.
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  timeout: 60_000,
  // A simulated 3D model takes a few seconds, more on a slow CI machine: the default five
  // seconds of an expectation failed there by a hair. The tests check behaviour, not speed.
  expect: { timeout: 15_000 },
  globalSetup: './app/wait-for-app.ts',
  use: {
    baseURL: appUrl,
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
});
