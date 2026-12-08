// The desktop application: what the window does around the interface (ADR 0058). Each test
// starts the application of the AppImage as a user who never started it, under its own home
// folder. Screenshots go to data/shots/desktop/.
import { execFile } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer, type Server } from 'node:net';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test, type ElectronApplication, type Page } from '@playwright/test';
import {
  expectNothingLeft,
  interfaceShown,
  libraryOf,
  newHome,
  runningFrom,
  startWindow,
  windowLog,
} from './launch';

const shotsDir = fileURLToPath(new URL('../../data/shots/desktop/', import.meta.url));

async function screenshot(page: Page, name: string) {
  mkdirSync(shotsDir, { recursive: true });
  await page.screenshot({
    path: join(shotsDir, `${name}.png`),
    animations: 'disabled',
  });
}

/** Replaces what would leave the window (the browser, the file manager) and records it. */
async function recordWhatLeaves(app: ElectronApplication) {
  await app.evaluate(({ shell }) => {
    const left: string[] = [];
    (globalThis as unknown as { left: string[] }).left = left;
    shell.openExternal = async (address) => void left.push(`browser: ${address}`);
    shell.openPath = async (path) => (left.push(`folder: ${path}`), '');
  });
  return () => app.evaluate(() => (globalThis as unknown as { left: string[] }).left);
}

test('the window shows the interface of the control plane it started', async () => {
  const { app, page, home } = await startWindow();
  const url = await interfaceShown(page);

  await expect(page).toHaveTitle('Glaise3D studio');
  await expect(page.getByRole('button', { name: 'Demo' })).toBeVisible();
  await expect(page.getByRole('list', { name: 'Workers' }).getByRole('listitem')).toHaveCount(5);
  expect(windowLog(home)).toContain(`the control plane listens on ${url}`);
  // One window, and a page that reaches nothing of the application behind it.
  expect(app.windows()).toHaveLength(1);
  expect(await page.evaluate(() => [typeof require, typeof process, typeof module])).toEqual([
    'undefined',
    'undefined',
    'undefined',
  ]);
  // The six simulated workers are processes of this control plane, each with its log.
  const names = runningFrom(home).map((process) => process.name);
  expect(names.filter((name) => name === 'glaise')).toHaveLength(1);
  expect(names.filter((name) => name.startsWith('glaise-mock'))).toHaveLength(6);
  for (const worker of ['image', 'shape', 'judge', 'rig', 'animation', 'assembly']) {
    expect(existsSync(join(libraryOf(home), 'logs', `${worker}.log`)), worker).toBe(true);
  }
  await screenshot(page, '01-window');
  await app.close();
});

test('the window goes nowhere else, and a link to another site goes to the browser', async () => {
  const { app, page } = await startWindow();
  const url = await interfaceShown(page);
  const whatLeft = await recordWhatLeaves(app);

  // Nothing is granted to the page.
  const granted = await page.evaluate(async () => {
    const asked = await Notification.requestPermission();
    const state = (await navigator.permissions.query({ name: 'geolocation' })).state;
    return [asked, state];
  });
  expect(granted).toEqual(['denied', 'denied']);

  // A new window is refused, and its address goes to the browser.
  const refused = await page.evaluate(() => window.open('https://example.org/new-window') === null);
  expect(refused, 'no window is opened').toBe(true);

  // The page tries to leave, for a file then for another site: it stays where it is. What the
  // window shows is asked to the application: Playwright goes on waiting for the navigation
  // that was refused.
  await page.evaluate(() => (location.href = 'file:///etc/passwd'));
  await page.evaluate(() => (location.href = 'https://example.org/elsewhere'));
  await expect
    .poll(whatLeft)
    .toEqual(['browser: https://example.org/new-window', 'browser: https://example.org/elsewhere']);
  const shown = await app.evaluate(({ BrowserWindow }) => {
    const contents = BrowserWindow.getAllWindows()[0].webContents;
    return [contents.getURL(), contents.getTitle()];
  });
  expect(shown).toEqual([`${url}/`, 'Glaise3D studio']);
  expect(app.windows()).toHaveLength(1);
  await app.close();
});

test('a file the interface builds is saved where the user says', async () => {
  // A home folder as a desktop prepares it, with its downloads folder declared.
  const home = newHome();
  for (const folder of ['Downloads', 'Documents', '.config']) mkdirSync(join(home, folder));
  writeFileSync(join(home, '.config', 'user-dirs.dirs'), 'XDG_DOWNLOAD_DIR="$HOME/Downloads"\n');
  const { app, page } = await startWindow({ home });
  await interfaceShown(page);
  const chosen = join(home, 'Documents', 'teapot.stl');
  // The save dialog is the system's; the test answers in its place and keeps what it was asked.
  await app.evaluate(({ dialog }, answer) => {
    dialog.showSaveDialogSync = ((_window: unknown, options: { defaultPath?: string }) => {
      (globalThis as unknown as { proposed?: string }).proposed = options.defaultPath;
      return answer;
    }) as typeof dialog.showSaveDialogSync;
  }, chosen);

  // What the export of the interface does: a file built in the page, handed to a download link.
  await page.evaluate(() => {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob(['solid teapot'], { type: 'model/stl' }));
    link.download = 'teapot.stl';
    document.body.append(link);
    link.click();
  });

  await expect.poll(() => existsSync(chosen) && readFileSync(chosen, 'utf8')).toBe('solid teapot');
  // It was proposed in the downloads folder of the user, under the name the interface gave it.
  const proposed = await app.evaluate(
    () => (globalThis as unknown as { proposed?: string }).proposed,
  );
  expect(proposed).toBe(join(home, 'Downloads', 'teapot.stl'));
  await app.close();
});

test('a second start shows the window that exists and opens no other', async () => {
  const { app, page, home } = await startWindow();
  await interfaceShown(page);
  await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].minimize());

  // The second start ends by itself, having only told the first one.
  const ended = await new Promise<number | null>((resolve) => {
    const second = execFile(process.env.GLAISE_WINDOW!, {
      env: { ...process.env, HOME: home },
    });
    second.once('exit', resolve);
  });
  expect(ended).toBe(0);

  await expect
    .poll(() => app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].isMinimized()))
    .toBe(false);
  expect(app.windows()).toHaveLength(1);
  expect(runningFrom(home).filter((process) => process.name === 'glaise')).toHaveLength(1);
  await app.close();
});

test('closing the window stops everything', async () => {
  const { app, page, home } = await startWindow();
  await interfaceShown(page);
  expect(runningFrom(home).length).toBeGreaterThan(7);

  await page.close(); // what the close button of the window does
  await expectNothingLeft(home, 'processes left after the window was closed');
  expect(windowLog(home)).toContain('stopped');
});

test('a window that is killed leaves no control plane and no worker behind', async () => {
  const { app, page, home } = await startWindow();
  await interfaceShown(page);

  // No chance to stop anything: the control plane sees its pipe close and stops by itself.
  app.process().kill('SIGKILL');
  await expectNothingLeft(home, 'processes outlived a window that was killed');
});

test('a control plane that cannot start gives the error page, and trying again works', async () => {
  const home = newHome();
  // The library cannot be created where a file is in the way.
  const inTheWay = join(home, '.local');
  writeFileSync(inTheWay, 'not a folder');
  const { app, page } = await startWindow({ home });
  const whatLeft = await recordWhatLeaves(app);

  await expect(page.getByRole('heading', { name: 'Glaise3D could not start' })).toBeVisible();
  await expect(page.getByText(join(libraryOf(home), 'logs', 'glaise.log'))).toBeVisible();
  await screenshot(page, '02-error-page');

  await page.getByRole('link', { name: 'Open the logs folder' }).click();
  await expect.poll(whatLeft).toEqual([`folder: ${join(libraryOf(home), 'logs')}`]);
  await expect(page.getByRole('heading', { name: 'Glaise3D could not start' })).toBeVisible();

  // Trying again fails the same way while the cause is there, and works once it is gone.
  await page.getByRole('link', { name: 'Try again' }).click();
  await expect(page.getByRole('heading', { name: 'Glaise3D could not start' })).toBeVisible();
  rmSync(inTheWay);
  await page.getByRole('link', { name: 'Try again' }).click();
  await interfaceShown(page);
  await expect(page.getByRole('button', { name: 'Demo' })).toBeVisible();

  await app.close();
  await expectNothingLeft(home, 'processes left after the window was closed');
});

test('a control plane that ends by itself is not started again in silence', async () => {
  const { app, page, home } = await startWindow({
    env: { LANG: 'fr_FR.UTF-8', LANGUAGE: 'fr' },
  });
  await interfaceShown(page);
  const controlPlane = runningFrom(home).find((running) => running.name === 'glaise')!;

  process.kill(controlPlane.pid, 'SIGKILL');
  // In the language of the system, here French.
  await expect(page.getByRole('heading', { name: 'Glaise3D s’est arrêté' })).toBeVisible();
  await expect
    .poll(() => runningFrom(home).filter((running) => running.name.startsWith('glaise-mock')))
    .toEqual([]);
  await screenshot(page, '03-error-page-french');

  await page.getByRole('link', { name: 'Réessayer' }).click();
  await interfaceShown(page);
  expect(runningFrom(home).find((running) => running.name === 'glaise')!.pid).not.toBe(
    controlPlane.pid,
  );
  await app.close();
  await expectNothingLeft(home, 'processes left after the window was closed');
});

test('a taken port gives the next one, kept afterwards for the settings of the interface', async () => {
  // Something else listens on 7900, as the demo of the archive would.
  const other: Server = createServer();
  await new Promise<void>((resolve) => other.listen({ host: '127.0.0.1', port: 7900 }, resolve));
  const first = await startWindow();
  expect(await interfaceShown(first.page)).toBe('http://127.0.0.1:7901');
  await first.page.evaluate(() => localStorage.setItem('kept-by-the-test', 'yes'));
  await first.app.close();
  await expectNothingLeft(first.home, 'processes left after the window was closed');
  await new Promise((resolve) => other.close(resolve));

  // 7900 is free again: the window keeps its address, and the page what it stored there.
  const second = await startWindow({ home: first.home });
  expect(await interfaceShown(second.page)).toBe('http://127.0.0.1:7901');
  expect(await second.page.evaluate(() => localStorage.getItem('kept-by-the-test'))).toBe('yes');
  await second.app.close();
});
