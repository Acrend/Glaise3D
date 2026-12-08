// Glaise3D as a desktop application: a window around the interface, and nothing more
// (ADR 0058). This file is the life of the application; each thing it does is a file beside it.
//
//   start    one instance only; start the control plane of the package; show its interface
//   failure  the control plane did not start, or ended: the error page, with the logs
//   stop     the last window closes: stop the control plane, wait for its end, quit
import { randomUUID } from 'node:crypto';
import { mkdirSync, rmSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { app, Menu, shell, type BrowserWindow } from 'electron';
import { startControlPlane, type ControlPlane } from './control-plane.js';
import { errorPage, type Problem } from './error-page.js';
import type { ShellRequest } from './links.js';
import { openLog, setAsideWhenLarge } from './log.js';
import { demoLibrary, programName } from './places.js';
import { choosePort, portIsFree } from './port.js';
import { readRemembered, writeRemembered } from './remembered.js';
import { openWindow } from './window.js';

// What the package carries beside the window: the control plane, the simulated worker and the
// built interface. Run from the sources, they are in `desktop/resources`.
const resources = app.isPackaged ? process.resourcesPath : join(app.getAppPath(), 'resources');
const icon = join(app.getAppPath(), 'assets', 'icon.png');

const library = demoLibrary({
  platform: process.platform,
  env: process.env,
  home: homedir(),
  cwd: process.cwd()
});
const logsDir = join(library, 'logs');
const controlPlaneLog = join(logsDir, 'glaise.log');
// What the window keeps for itself, beside what Chromium keeps there.
const rememberedFile = join(app.getPath('userData'), 'window.json');
const readyDir = join(app.getPath('userData'), 'ready');

let window: BrowserWindow | undefined;
/** The control plane running or starting; nothing while the error page is shown. */
let controlPlane: Promise<ControlPlane | undefined> = Promise.resolve(undefined);
let interfaceUrl: string | undefined;
let quitting = false;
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
  log(`Glaise3D ${app.getVersion()} (Electron ${process.versions.electron}), library ${library}`);
  if (app.commandLine.hasSwitch('no-sandbox')) {
    log('started with --no-sandbox: the sandbox of Chromium is off for this window');
  }
  window = openWindow(icon, { interfaceUrl: () => interfaceUrl, asked });
  window.on('closed', () => (window = undefined));
  await showTheInterface();
}

/** Starts a control plane and shows its interface, or the error page when none comes up. */
async function showTheInterface(): Promise<void> {
  controlPlane = startTheControlPlane();
  const started = await controlPlane;
  if (quitting || window === undefined) return;
  if (started === undefined) {
    await showTheErrorPage('did-not-start');
    return;
  }
  interfaceUrl = started.url;
  // A control plane that ends by itself is not started again in silence: the user is told.
  void started.ended.then(() => {
    if (!quitting && interfaceUrl === started.url) void showTheErrorPage('stopped');
  });
  await window.loadURL(started.url).catch((error) => log(`the interface did not load: ${error}`));
}

async function startTheControlPlane(): Promise<ControlPlane | undefined> {
  try {
    mkdirSync(logsDir, { recursive: true });
    setAsideWhenLarge(controlPlaneLog);
    // Ready files left by a window that was killed: this instance is the only one, none is in use.
    rmSync(readyDir, { recursive: true, force: true });
    mkdirSync(readyDir, { recursive: true });
    const remembered = readRemembered(rememberedFile);
    const started = await startControlPlane({
      program: join(resources, 'bin', programName('glaise', process.platform)),
      uiDir: join(resources, 'share', 'ui'),
      dataDir: library,
      port: await choosePort(remembered.port, portIsFree),
      readyFile: join(readyDir, `${randomUUID()}.json`),
      logFile: controlPlaneLog
    });
    const port = Number(new URL(started.url).port);
    if (port !== remembered.port) writeRemembered(rememberedFile, { port });
    log(`the control plane listens on ${started.url}`);
    return started;
  } catch (error) {
    log(`no control plane: ${error}`);
    return undefined;
  }
}

async function showTheErrorPage(problem: Problem): Promise<void> {
  interfaceUrl = undefined;
  controlPlane = Promise.resolve(undefined);
  if (window === undefined) return;
  log(`error page shown: ${problem}`);
  const page = errorPage(problem, controlPlaneLog, app.getLocale());
  await window.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(page)}`);
}

/** A link of the error page was followed. */
function asked(request: ShellRequest): void {
  if (request === 'open-logs') void shell.openPath(logsDir);
  else void showTheInterface();
}

/** Quitting waits until the control plane has ended: closing the window leaves no process. */
function stopBeforeQuitting(event: Electron.Event): void {
  if (quitting) return;
  quitting = true;
  event.preventDefault();
  void controlPlane
    .then((running) => running?.stop())
    .catch((error) => log(`the control plane did not stop well: ${error}`))
    .finally(() => {
      log('stopped');
      app.quit();
    });
}
