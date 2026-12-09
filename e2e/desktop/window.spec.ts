// The desktop application: what the window does around the interface (ADR 0058). Each test
// starts the application of the AppImage as a user who never started it, under its own home
// folder. Screenshots go to data/shots/desktop/.
import { execFile, spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { createServer as createHttpServer } from 'node:http';
import { createServer, type AddressInfo, type Server } from 'node:net';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test, type ElectronApplication, type Page } from '@playwright/test';
import {
  expectNothingLeft,
  interfaceShown,
  libraryOf,
  newHome,
  runningFrom,
  startWindow,
  WINDOW_ARGUMENTS,
  windowEnvironment,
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

test('the package carries the licences of what it holds, and no library it does not use', () => {
  const packageDir = dirname(process.env.GLAISE_WINDOW!);
  for (const licence of [
    'LICENSE.electron.txt',
    'LICENSES.chromium.html',
    'LICENSE.appimage-runtime.txt',
    join('resources', 'LICENSE'),
    join('resources', 'NOTICE'),
  ]) {
    expect(existsSync(join(packageDir, licence)), licence).toBe(true);
  }
  // The libraries the packaging tool adds by itself, without their licences, are taken out.
  expect(existsSync(join(packageDir, 'usr', 'lib'))).toBe(false);
});

test('the window goes nowhere else, and a link to another site goes to the browser', async () => {
  const { app, page } = await startWindow();
  const url = await interfaceShown(page);
  // Loaded, before anything is tried on it: its title is the one the interface gives itself.
  await expect(page).toHaveTitle('Glaise3D studio');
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
  const shown = () =>
    app.evaluate(({ BrowserWindow }) => {
      const contents = BrowserWindow.getAllWindows()[0].webContents;
      return [contents.getURL(), contents.getTitle()];
    });
  await expect.poll(shown).toEqual([`${url}/`, 'Glaise3D studio']);
  expect(app.windows()).toHaveLength(1);
  await app.close();
});

test('the window asks the control plane it started and no other program', async () => {
  // Another program of this machine that answers on a port of its own.
  let asked = 0;
  const other = createHttpServer((_request, response) => {
    asked += 1;
    response.end('not the control plane');
  });
  const otherUrl = await listening(other, 0);
  const { app, page } = await startWindow();
  try {
    const url = await interfaceShown(page);
    // Asked with the network of the window, past the rules of the page itself (the policy of
    // the interface already keeps its scripts from asking another address).
    const answers = await app.evaluate(
      async ({ BrowserWindow }, addresses) => {
        const { session } = BrowserWindow.getAllWindows()[0].webContents;
        const answers: string[] = [];
        for (const address of addresses) {
          answers.push(
            await session.fetch(address).then(
              (response) => response.text(),
              (error) => String(error),
            ),
          );
        }
        return answers;
      },
      [`${url}/healthz`, otherUrl],
    );
    expect(answers[0].trim()).toBe('ok');
    expect(answers[1]).toContain('ERR_BLOCKED_BY_CLIENT');
    expect(asked, 'requests that reached the other program').toBe(0);
  } finally {
    await app.close();
    await new Promise((resolve) => other.close(resolve));
  }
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
    dialog.showSaveDialogSync = ((_window: unknown, options: unknown) => {
      (globalThis as unknown as { asked?: unknown }).asked = options;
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
  // It was proposed in the downloads folder of the user, under the name the interface gave it,
  // and a file of that name is not replaced without a question (the dialog of Linux would).
  const asked = await app.evaluate(() => (globalThis as unknown as { asked?: unknown }).asked);
  expect(asked).toEqual({
    defaultPath: join(home, 'Downloads', 'teapot.stl'),
    properties: ['showOverwriteConfirmation'],
  });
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
  expect(windowLog(home)).toContain(' stopped\n');
});

test('a window that is killed leaves no control plane and no worker behind', async () => {
  const { app, page, home } = await startWindow();
  await interfaceShown(page);
  // What must end is there before the window is killed: the control plane and its six workers.
  const names = runningFrom(home).map((running) => running.name);
  expect(names.filter((name) => name === 'glaise')).toHaveLength(1);
  expect(names.filter((name) => name.startsWith('glaise-mock'))).toHaveLength(6);

  // No chance to stop anything: the control plane sees its pipe close and stops by itself.
  app.process().kill('SIGKILL');
  await expectNothingLeft(home, 'processes outlived a window that was killed');
});

test('a control plane that cannot start gives the error page, and trying again works', async () => {
  const home = newHome();
  // The control plane cannot open its database where a folder is in the way.
  const inTheWay = join(libraryOf(home), 'glaise.db');
  mkdirSync(inTheWay, { recursive: true });
  const { app, page } = await startWindow({ home });
  const whatLeft = await recordWhatLeaves(app);
  const failures = () => windowLog(home).split('error page shown: did-not-start').length - 1;

  await expect(page.getByRole('heading', { name: 'Glaise3D could not start' })).toBeVisible();
  // The page gives the error the control plane ended on, in its own words, and where the
  // logs are.
  await expect(page.getByText(`cannot open the database ${inTheWay}`)).toBeVisible();
  await expect(page.getByText(join(libraryOf(home), 'logs'), { exact: true })).toBeVisible();
  expect(failures()).toBe(1);
  await screenshot(page, '02-error-page');

  await page.getByRole('link', { name: 'Open the logs folder' }).click();
  await expect.poll(whatLeft).toEqual([`folder: ${join(libraryOf(home), 'logs')}`]);
  await expect(page.getByRole('heading', { name: 'Glaise3D could not start' })).toBeVisible();

  // Trying again fails the same way while the cause is there: a second failure is written,
  // the page is the same. It works once the cause is gone.
  await page.getByRole('link', { name: 'Try again' }).click();
  await expect.poll(failures).toBe(2);
  await expect(page.getByRole('heading', { name: 'Glaise3D could not start' })).toBeVisible();
  rmSync(inTheWay, { recursive: true });
  await page.getByRole('link', { name: 'Try again' }).click();
  await interfaceShown(page);
  await expect(page.getByRole('button', { name: 'Demo' })).toBeVisible();

  // Killed, this control plane ends on no error of its own: the errors of the two starts
  // before it, still in the same log, are not given as the reason.
  process.kill(runningFrom(home).find((running) => running.name === 'glaise')!.pid, 'SIGKILL');
  await expect(page.getByRole('heading', { name: 'Glaise3D has stopped' })).toBeVisible();
  await expect(page.getByText('What it said when it ended')).toHaveCount(0);
  await expect(page.getByText('cannot open the database')).toHaveCount(0);

  await app.close();
  await expectNothingLeft(home, 'processes left after the window was closed');
});

test('a window started on a library that another Glaise3D uses says so', async () => {
  const home = newHome();
  const library = libraryOf(home);
  mkdirSync(library, { recursive: true });
  // Another control plane on the same library, as the demo of the archive would be: the one of
  // the package, on a port the system chooses. Its ready file, which names it, says when it
  // holds the library.
  const program = join(dirname(process.env.GLAISE_WINDOW!), 'resources', 'bin', 'glaise');
  const ready = join(home, 'other-ready.json');
  const other = spawn(
    program,
    ['serve', '--listen', '127.0.0.1:0', '--data-dir', library, '--ready-file', ready],
    { stdio: 'ignore' },
  );
  const otherEnded = new Promise<void>((resolve) => {
    other.once('exit', () => resolve());
    other.once('error', () => resolve());
  });
  const whoIsReady = () => {
    try {
      return JSON.parse(readFileSync(ready, 'utf8')).pid;
    } catch {
      return undefined; // not written yet
    }
  };
  try {
    await expect.poll(whoIsReady).toBe(other.pid);
    const { app, page } = await startWindow({ home });
    await expect(page.getByRole('heading', { name: 'Glaise3D could not start' })).toBeVisible();
    await expect(
      page.getByText(`another Glaise3D is already running on the library ${library}`),
    ).toBeVisible();
    await screenshot(page, '02-error-page-library-in-use');

    // The other one ran all that time. Once it is stopped, trying again works.
    expect(other.exitCode).toBeNull();
    other.kill('SIGTERM');
    await otherEnded;
    await page.getByRole('link', { name: 'Try again' }).click();
    await interfaceShown(page);
    await app.close();
    await expectNothingLeft(home, 'processes left after the window was closed');
  } finally {
    other.kill('SIGKILL');
    await otherEnded;
  }
});

test('trying again twice starts one control plane, even where no log can be written', async () => {
  const home = newHome();
  // Neither the library nor its logs can be created where a file is in the way.
  const inTheWay = join(home, '.local');
  writeFileSync(inTheWay, 'not a folder');
  const { app, page } = await startWindow({ home });
  await expect(page.getByRole('heading', { name: 'Glaise3D could not start' })).toBeVisible();
  rmSync(inTheWay);

  // Two clicks before the first has shown anything: the second one finds a start under way.
  await page.getByRole('link', { name: 'Try again' }).dblclick();
  await interfaceShown(page);
  await expect(page.getByRole('list', { name: 'Workers' }).getByRole('listitem')).toHaveCount(5);
  const names = runningFrom(home).map((running) => running.name);
  expect(names.filter((name) => name === 'glaise')).toHaveLength(1);
  expect(names.filter((name) => name.startsWith('glaise-mock'))).toHaveLength(6);
  const log = windowLog(home);
  expect(log.split('the control plane listens on').length - 1).toBe(1);
  expect(log, 'the second click was received').toContain('a start is under way');

  await app.close();
  await expectNothingLeft(home, 'processes left after the window was closed');
});

test('a window asked to quit while its control plane starts leaves nothing behind', async () => {
  // A control plane that does not start before it is told to: the one of the package, behind
  // a script that waits for a file in the home folder.
  const program = join(dirname(process.env.GLAISE_WINDOW!), 'resources', 'bin', 'glaise');
  renameSync(program, `${program}.real`);
  writeFileSync(
    program,
    '#!/bin/sh\nwhile [ ! -e "$HOME/go" ]; do sleep 0.1; done\nexec "$0.real" "$@"\n',
    { mode: 0o755 },
  );
  const home = newHome();
  // Started as a program: Playwright only gives a window once it shows a page.
  const window = spawn(process.env.GLAISE_WINDOW!, WINDOW_ARGUMENTS, {
    env: windowEnvironment(home),
    stdio: 'ignore',
  });
  try {
    // The script runs: the window has a control plane, which does not listen yet.
    await expect.poll(() => runningFrom(home).map((running) => running.name)).toContain('glaise');
    // Asked to quit, as the session does when it ends; only then may the control plane start.
    window.kill('SIGTERM');
    writeFileSync(join(home, 'go'), '');
    await expectNothingLeft(home, 'processes left after the window was asked to quit while starting');

    // The window never showed it, and did not have to kill it: the control plane found its
    // pipe closed when it started at last, and stopped by itself.
    const log = windowLog(home);
    expect(log).not.toContain('the control plane listens on');
    expect(log).toContain(' stopped\n');
    const controlPlaneLog = join(libraryOf(home), 'logs', 'glaise.log');
    expect(readFileSync(controlPlaneLog, 'utf8')).toContain('the standard input was closed');
  } finally {
    window.kill('SIGKILL');
    renameSync(`${program}.real`, program);
  }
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
  const other = createServer();
  await listening(other, 7900);
  const home = newHome();
  try {
    const first = await startWindow({ home });
    try {
      expect(await interfaceShown(first.page)).toBe('http://127.0.0.1:7901');
      await first.page.evaluate(() => localStorage.setItem('kept-by-the-test', 'yes'));
    } finally {
      await first.app.close();
    }
  } finally {
    await new Promise((resolve) => other.close(resolve));
  }
  await expectNothingLeft(home, 'processes left after the window was closed');

  // 7900 is free again: the window keeps its address, and the page what it stored there.
  const second = await startWindow({ home });
  expect(await interfaceShown(second.page)).toBe('http://127.0.0.1:7901');
  expect(await second.page.evaluate(() => localStorage.getItem('kept-by-the-test'))).toBe('yes');
  await second.app.close();
});

/** Listens on a port of the loopback address (0: any) and returns the address to ask. */
function listening(server: Server, port: number): Promise<string> {
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen({ host: '127.0.0.1', port }, () => {
      resolve(`http://127.0.0.1:${(server.address() as AddressInfo).port}/`);
    });
  });
}
