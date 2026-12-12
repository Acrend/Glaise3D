// Glaise3D as a desktop application: a window around the interface, and nothing more
// (ADR 0058). This file is the life of the application; each thing it does is a file beside it.
//
//   start    one instance only; start the control plane of the package; show its interface
//   failure  the control plane did not start, ended, or its page was lost: stop what is left of
//            it, then the error page, with the logs and a way to try again
//   stop     the last window closes: stop the control plane, wait for its end, quit
import { randomUUID } from 'node:crypto';
import { existsSync, mkdirSync, rmSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { app, Menu, shell, type BrowserWindow } from 'electron';
import { startControlPlane, type ControlPlane } from './control-plane.js';
import { errorPage, type Problem } from './error-page.js';
import type { ShellRequest } from './links.js';
import { openLog, setAsideWhenLarge } from './log.js';
import { chooseLaunch, library as libraryOf, programName } from './places.js';
import { choosePort, portIsFree } from './port.js';
import { readRemembered, writeRemembered, type Remembered } from './remembered.js';
import { openWindow } from './window.js';

// What the package carries beside the window: the control plane, the simulated worker, the
// built interface, and the code of the real workers with uv to install their engines. Run from the sources, they are in `desktop/resources`.
const resources = app.isPackaged ? process.resourcesPath : join(app.getAppPath(), 'resources');
const icon = join(app.getAppPath(), 'assets', 'icon.png');

const system = {
  platform: process.platform,
  env: process.env,
  home: homedir(),
  cwd: process.cwd()
};
// The code of the real workers, where the control plane looks for it (`--workers-dir`).
const launch = chooseLaunch(system, {
  argv: process.argv,
  carriesWorkers: existsSync(join(resources, 'share', 'glaise3d', 'workers', 'sdk')),
  hasNvidiaDriver: existsSync('/proc/driver/nvidia/version')
});
const library = libraryOf(system, launch);
const logsDir = join(library, 'logs');
const controlPlaneLog = join(logsDir, 'glaise.log');
// What the window keeps for itself, beside what Chromium keeps there.
const rememberedFile = join(app.getPath('userData'), 'window.json');
const readyDir = join(app.getPath('userData'), 'ready');

/**
 * One try at showing the interface: a control plane started for it, from the choice of its port
 * to its end. The window follows one at a time, so that two control planes never share the
 * library.
 */
interface Attempt {
  /** The control plane, once its port is chosen. */
  controlPlane?: ControlPlane;
  /** Set when the attempt failed or the application quits: nothing of it is shown any more. */
  over: boolean;
}

let window: BrowserWindow | undefined;
/** The attempt that is starting or shown; nothing while the error page waits for the user. */
let attempt: Attempt | undefined;
/** The address of the interface shown, which is all the window may ask (see window.ts). */
let interfaceUrl: string | undefined;
/** Quitting waits for the control plane to end: asked, then allowed once it has. */
let quit: 'not asked' | 'stopping' | 'stopped' = 'not asked';
let log = (_message: string) => {};

if (app.requestSingleInstanceLock()) {
  // A second start shows the window that exists instead of opening another.
  app.on('second-instance', () => {
    if (window === undefined) return;
    if (window.isMinimized()) window.restore();
    window.show();
    window.focus();
  });
  app.on('window-all-closed', () => app.quit());
  app.on('before-quit', stopBeforeQuitting);
  // No menu bar: the interface is the whole window (its few shortcuts are in shortcuts.ts).
  Menu.setApplicationMenu(null);
  // Not awaited here: Electron waits for this file to be loaded before it says it is ready.
  void app.whenReady().then(openTheWindow);
} else {
  app.quit();
}

async function openTheWindow(): Promise<void> {
  log = openLog(join(logsDir, 'window.log'));
  log(
    `Glaise3D ${app.getVersion()} (Electron ${process.versions.electron}), ${launch === 'demo' ? 'demo' : 'real workers'}, library ${library}`
  );
  if (app.commandLine.hasSwitch('no-sandbox')) {
    log('started with --no-sandbox: the sandbox of Chromium is off for this window');
  }
  // Ready files left by a window that was killed: this instance is the only one, none is in
  // use. One that cannot be removed harms nothing: each start has a file of a new name.
  try {
    rmSync(readyDir, { recursive: true, force: true });
  } catch (error) {
    log(`old ready files were not removed: ${error}`);
  }
  window = openWindow(icon, { interfaceUrl: () => interfaceUrl, asked, pageLost });
  window.on('closed', () => (window = undefined));
  await showTheInterface();
}

/** Starts a control plane and shows its interface, or the error page when that fails. */
async function showTheInterface(): Promise<void> {
  // One attempt at a time, decided before anything is awaited: "Try again" pressed twice starts
  // one control plane, not two.
  if (attempt !== undefined || quit !== 'not asked' || window === undefined) {
    log('asked to start while a start is under way or the window is leaving: nothing to do');
    return;
  }
  const mine: Attempt = { over: false };
  attempt = mine;
  try {
    const url = await startTheControlPlane(mine);
    if (url === undefined || mine.over) return;
    interfaceUrl = url;
    // A control plane that ends by itself is not started again in silence: the user is told.
    void mine.controlPlane?.ended.then(() => failed(mine, 'stopped', 'the control plane ended'));
    await window?.loadURL(url);
    showAnyway();
  } catch (error) {
    // A load given up for another one (the error page, the window closing, a page of the
    // interface that goes to another of its pages) is no failure of the interface.
    if ((error as { code?: string }).code === 'ERR_ABORTED') {
      log(`the first load of the interface was given up for another: ${error}`);
      return;
    }
    await failed(mine, 'did-not-start', String(error));
  }
}

/** The address of the control plane started for this attempt; nothing if it was given up. */
async function startTheControlPlane(mine: Attempt): Promise<string | undefined> {
  mkdirSync(logsDir, { recursive: true });
  setAsideWhenLarge(controlPlaneLog);
  mkdirSync(readyDir, { recursive: true });
  const remembered = readRemembered(rememberedFile);
  const port = await choosePort(remembered.port, portIsFree);
  if (mine.over) return undefined; // the window was closed meanwhile: nothing to start
  mine.controlPlane = startControlPlane({
    program: join(resources, 'bin', programName('glaise', process.platform)),
    launch,
    uiDir: join(resources, 'share', 'ui'),
    dataDir: library,
    port,
    readyFile: join(readyDir, `${randomUUID()}.json`),
    logFile: controlPlaneLog
  });
  const url = await mine.controlPlane.listening;
  log(`the control plane listens on ${url}`);
  remember(Number(new URL(url).port), remembered);
  return url;
}

/** Keeps the port for the next start. Not being able to is no reason not to show the interface. */
function remember(port: number, before: Remembered): void {
  if (port === before.port) return;
  try {
    writeRemembered(rememberedFile, { port });
  } catch (error) {
    log(`the port was not remembered: ${error}`);
  }
}

/**
 * An attempt failed: its control plane did not start, ended, or its page could not be shown.
 * What is left of the control plane is stopped first, so that trying again never starts a
 * second one beside it; then the error page is shown.
 */
async function failed(mine: Attempt, problem: Problem, why: string): Promise<void> {
  if (mine.over) return; // already failed, or the application quits: a consequence, not a cause
  mine.over = true;
  log(`${problem}: ${why}`);
  interfaceUrl = undefined;
  let said: string | undefined;
  try {
    await mine.controlPlane?.stop();
    // It has ended: on an error of its own that it wrote down, if this gives one.
    said = await mine.controlPlane?.ended;
    if (said !== undefined) log(`the control plane ended on: ${said}`);
    attempt = undefined;
  } catch (error) {
    // It keeps its place: trying again would start a second control plane beside it. Only
    // quitting is left, which the error page still allows.
    log(`the control plane could not be stopped, nothing will be started again: ${error}`);
  }
  if (quit === 'not asked') await showTheErrorPage(problem, said);
}

async function showTheErrorPage(problem: Problem, said?: string): Promise<void> {
  if (window === undefined) return;
  log(`error page shown: ${problem}`);
  const page = errorPage(problem, logsDir, app.getLocale(), said);
  await window
    .loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(page)}`)
    .catch((error) => log(`the error page did not load: ${error}`));
  showAnyway();
}

/** A page that never said it was ready to be shown (it failed first) is shown all the same. */
function showAnyway(): void {
  if (window !== undefined && !window.isVisible()) window.show();
}

/** A link of the error page was followed. */
function asked(request: ShellRequest): void {
  if (request === 'open-logs') void shell.openPath(logsDir);
  else void showTheInterface();
}

/** The process that draws the page ended by itself: the interface is not there any more. */
function pageLost(reason: string): void {
  if (attempt !== undefined) void failed(attempt, 'stopped', `the page was lost (${reason})`);
  else log(`the page was lost (${reason})`);
}

/**
 * Quitting waits until the control plane has ended: closing the window leaves no process. Every
 * request to quit is held back until then, however many come (Ctrl+Q twice, Ctrl+Q then the
 * close button); the last one, made here, goes through.
 */
function stopBeforeQuitting(event: Electron.Event): void {
  if (quit === 'stopped') return;
  event.preventDefault();
  if (quit === 'stopping') return;
  quit = 'stopping';
  const last = attempt;
  // An attempt that is still starting is given up: its control plane is stopped as soon as
  // there is one, and none is started if there was none yet.
  if (last !== undefined) last.over = true;
  void Promise.resolve(last?.controlPlane?.stop())
    .then(
      // The line the tests look for ends with "stopped" only when nothing had to be killed.
      (how) => log(how === 'killed' ? 'stopped, the control plane had to be killed' : 'stopped'),
      (error) => log(`the control plane could not be stopped: ${error}`)
    )
    .finally(() => {
      quit = 'stopped';
      app.quit();
    });
}
