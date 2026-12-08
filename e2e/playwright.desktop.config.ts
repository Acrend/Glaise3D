import { defineConfig } from '@playwright/test';

// The tests of the desktop application: the window of the AppImage built by
// `task package:appimage`, unpacked and started as a user starts it, with the simulated workers.
// Run them with `task test:appimage`, which gives them a display (Xvfb).
//
// Beside the tests of the window itself (desktop/), three files of the application's own tests
// run in it instead of in a browser: the studio, the library and the 3D viewer.
// Read by app/test.ts, in the process that lists the tests and in the one that runs them: the
// files shared with the browser tests get a window as their page.
process.env.GLAISE_WINDOW_TESTS = '1';

export default defineConfig({
  testDir: '.',
  testMatch: [
    'desktop/*.spec.ts',
    'app/studio.spec.ts',
    'app/library.spec.ts',
    'app/viewer.spec.ts',
  ],
  // Everything the tests write goes under data/, which git ignores.
  outputDir: '../data/playwright/desktop-results',
  reporter: [
    ['list'],
    ['html', { outputFolder: '../data/playwright/desktop-report', open: 'never' }],
  ],
  // Each test starts the application: one at a time, as a user has one.
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  globalSetup: './desktop/unpack.ts',
  projects: [{ name: 'window' }],
});
