// The window, closed around the interface: the page gets no access to the application (no Node,
// no preload, its own sandboxed process), may go nowhere but the control plane's address, opens
// no window, has every request to another address cancelled, is granted no permission, and
// saves a download where the user says.
import { dirname, join } from 'node:path';
import { app, BrowserWindow, dialog, shell, type Session, type WebContents } from 'electron';
import {
  mayOpenOutside,
  reachesInterface,
  shellRequest,
  staysInside,
  type ShellRequest
} from './links.js';
import { actionOf, zoomAfter } from './shortcuts.js';

export interface Guard {
  /** The address of the interface shown, or nothing while the error page is. */
  interfaceUrl(): string | undefined;
  /** A link of the error page was followed. */
  asked(request: ShellRequest): void;
  /** The process that draws the page ended without being asked to. */
  pageLost(reason: string): void;
}

export function openWindow(icon: string, guard: Guard): BrowserWindow {
  const window = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 480,
    minHeight: 480,
    // Shown once there is something to show: the interface, or the error page.
    show: false,
    icon,
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webviewTag: false
    }
  });
  window.once('ready-to-show', () => window.show());
  keepInside(window.webContents, guard);
  reachOnlyTheInterface(window.webContents.session, guard);
  refusePermissions(window.webContents.session);
  askWhereToSave(window);
  answerShortcuts(window);
  return window;
}

/** Refuses every address but the interface's; a link to another site goes to the browser. */
function keepInside(contents: WebContents, guard: Guard): void {
  const inside = (target: string) => {
    const home = guard.interfaceUrl();
    return home !== undefined && staysInside(target, home);
  };
  // The error page is the one page of the window that is not served: only the page that the
  // window shows now may ask, not one of the interface that held such a link, or that is
  // still there while the error page loads.
  const errorPageShown = () =>
    guard.interfaceUrl() === undefined && contents.getURL().startsWith('data:');
  const leave = (target: string) => {
    const request = shellRequest(target);
    if (request !== undefined) {
      if (errorPageShown()) guard.asked(request);
    } else if (mayOpenOutside(target)) {
      void shell.openExternal(target);
    }
  };
  const refuseOutside = (event: Electron.Event, target: string) => {
    if (inside(target)) return;
    event.preventDefault();
    leave(target);
  };
  contents.on('will-navigate', refuseOutside);
  contents.on('will-redirect', refuseOutside);
  // A frame inside the page goes nowhere else either, and takes nothing to the browser.
  contents.on('will-frame-navigate', (event) => {
    if (!event.isMainFrame && !inside(event.url)) event.preventDefault();
  });
  // No second window, ever: what asked for one leaves, or is a request of the error page.
  contents.setWindowOpenHandler(({ url }) => {
    leave(url);
    return { action: 'deny' };
  });
  contents.on('will-attach-webview', (event) => event.preventDefault());
  contents.on('render-process-gone', (_event, details) => {
    if (details.reason !== 'clean-exit') guard.pageLost(details.reason);
  });
}

/**
 * Whatever the page holds (a picture, a frame, a script, a socket), the window asks the control
 * plane it started and no other machine or program: every other HTTP or WebSocket request is
 * cancelled. This is a second wall behind the policy the interface is served with (ADR 0044),
 * not a complete one: a peer connection (WebRTC), which the interface never opens, does not
 * pass here.
 */
function reachOnlyTheInterface(session: Session, guard: Guard): void {
  const everything = { urls: ['http://*/*', 'https://*/*', 'ws://*/*', 'wss://*/*'] };
  session.webRequest.onBeforeRequest(everything, (request, answer) => {
    const home = guard.interfaceUrl();
    answer({ cancel: home === undefined || !reachesInterface(request.url, home) });
  });
}

/** The interface asks for no permission (camera, position, notifications...): none is given. */
function refusePermissions(session: Session): void {
  session.setPermissionRequestHandler((_contents, _permission, answer) => answer(false));
  session.setPermissionCheckHandler(() => false);
}

/**
 * A file the interface builds (an export, a picture) is saved where the user says. The dialog
 * opens in the folder of the last file saved, and first in the system's downloads folder.
 */
function askWhereToSave(window: BrowserWindow): void {
  let folder = app.getPath('downloads');
  window.webContents.session.on('will-download', (_event, item) => {
    const chosen = dialog.showSaveDialogSync(window, {
      defaultPath: join(folder, item.getFilename()),
      // Asked on Linux only: there the dialog replaces a file of the same name without a word.
      properties: ['showOverwriteConfirmation']
    });
    if (chosen === undefined) {
      item.cancel();
      return;
    }
    folder = dirname(chosen);
    item.setSavePath(chosen);
  });
}

function answerShortcuts(window: BrowserWindow): void {
  const contents = window.webContents;
  contents.on('before-input-event', (event, input) => {
    if (input.type !== 'keyDown') return;
    const action = actionOf(input);
    if (action === undefined) return;
    event.preventDefault();
    // No reload while a page is on its way: it would give the previous page back, the error
    // page in place of an interface that is starting for instance.
    if (action === 'reload' && contents.isLoadingMainFrame()) return;
    if (action === 'reload') contents.reload();
    else if (action === 'full-screen') window.setFullScreen(!window.isFullScreen());
    else if (action === 'quit') app.quit();
    else if (action === 'zoom-reset') contents.setZoomLevel(0);
    else contents.setZoomLevel(zoomAfter(contents.getZoomLevel(), action));
  });
}
