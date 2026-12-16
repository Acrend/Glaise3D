// Starts the desktop application for a test, as a user who has never started it: a home folder
// of its own, so an empty library, no remembered port and no setting of the interface.
import { mkdtempSync, readdirSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  _electron as electron,
  expect,
  type ElectronApplication,
  type Page,
} from '@playwright/test';

export interface Started {
  app: ElectronApplication;
  /** The one window of the application. */
  page: Page;
  /** The home folder given to the application. */
  home: string;
}

export interface StartOptions {
  /** Start again in the home folder of an earlier start. */
  home?: string;
  env?: Record<string, string>;
}

export function newHome(): string {
  return mkdtempSync(join(tmpdir(), 'glaise-home-'));
}

/**
 * The arguments every test starts the application with. The test container has no GPU, and
 * Chromium refuses WebGL on a software renderer unless told otherwise: without them the viewer
 * shows its "cannot show 3D" message.
 */
export const WINDOW_ARGUMENTS = ['--ignore-gpu-blocklist', '--enable-unsafe-swiftshader'];

/** The environment of an application started in this home folder. */
export function windowEnvironment(
  home: string,
  more: Record<string, string> = {},
): Record<string, string> {
  const env: Record<string, string> = {};
  for (const [name, value] of Object.entries(process.env)) {
    // The folders of the application follow HOME alone.
    if (value !== undefined && !name.startsWith('XDG_') && !name.startsWith('GLAISE_')) {
      env[name] = value;
    }
  }
  // The demo, even on a machine with an NVIDIA driver (a container sees the one of its host).
  // Simulated jobs five times faster than the demo: the tests check behaviour, not patience.
  return {
    ...env,
    HOME: home,
    GLAISE_DESKTOP_LAUNCH: 'demo',
    GLAISE_MOCK_SPEED: '0.2',
    ...more,
  };
}

/**
 * Starts the application and gives its window. Playwright gives nothing before the window holds
 * a first page, the interface or the error page: a test of what happens before that starts the
 * program itself.
 */
export async function startWindow(options: StartOptions = {}): Promise<Started> {
  const home = options.home ?? newHome();
  const app = await electron.launch({
    executablePath: process.env.GLAISE_WINDOW!,
    args: WINDOW_ARGUMENTS,
    env: windowEnvironment(home, options.env),
  });
  const page = await app.firstWindow();
  return { app, page, home };
}

/**
 * Waits until the window shows the interface, and returns the address it was given. The window
 * gives its control plane 20 seconds to listen: the test waits a little longer than that. The
 * address changes as soon as the window starts to load the interface, before the page has a body:
 * a test that reaches into the page waits for its document too.
 */
export async function interfaceShown(page: Page): Promise<string> {
  await expect(page).toHaveURL(/^http:\/\/127\.0\.0\.1:\d+\//, { timeout: 30_000 });
  await page.waitForLoadState('domcontentloaded');
  return new URL(page.url()).origin;
}

export function libraryOf(home: string): string {
  return join(home, '.local', 'share', 'glaise3d-demo');
}

export function windowLog(home: string): string {
  return readFileSync(join(libraryOf(home), 'logs', 'window.log'), 'utf8');
}

/** A process started from this home folder that still runs. */
export interface Running {
  pid: number;
  name: string;
}

/**
 * The processes that carry this home folder in their environment and still run: the window,
 * what Chromium starts for it, the control plane and its workers. One that ended and that
 * nobody collected yet (a zombie) does not count.
 */
export function runningFrom(home: string): Running[] {
  const running: Running[] = [];
  for (const entry of readdirSync('/proc')) {
    if (!/^\d+$/.test(entry)) continue;
    try {
      const environment = readFileSync(`/proc/${entry}/environ`, 'utf8').split('\0');
      if (!environment.includes(`HOME=${home}`)) continue;
      const stat = readFileSync(`/proc/${entry}/stat`, 'utf8');
      const state = stat.slice(stat.lastIndexOf(')') + 2, stat.lastIndexOf(')') + 3);
      if (state === 'Z') continue;
      running.push({
        pid: Number(entry),
        name: readFileSync(`/proc/${entry}/comm`, 'utf8').trim(),
      });
    } catch {
      // The process ended while it was read, or belongs to another user.
    }
  }
  return running;
}

/** Waits until nothing started from this home folder runs any more. */
export async function expectNothingLeft(home: string, why: string): Promise<void> {
  await expect
    .poll(() => runningFrom(home).map((process) => `${process.name} (${process.pid})`), {
      message: why,
      timeout: 20_000,
    })
    .toEqual([]);
}
