// The window, closed around the interface: the page gets no access to the application (no Node,
// no preload, its own sandboxed process), may go nowhere but the control plane's address, opens
// no window, is granted no permission, and saves a download where the user says.
import { dirname, join } from 'node:path';
import { app, BrowserWindow, dialog, shell, type Session, type WebContents } from 'electron';
import { mayOpenOutside, shellRequest, staysInside, type ShellRequest } from './links.js';
import { actionOf, zoomAfter } from './shortcuts.js';

export interface Guard {
  /** The address of the interface shown, or nothing while the error page is. */
  interfaceUrl(): string | undefined;
  /** A link of the error page was followed. */
  asked(request: ShellRequest): void;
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
  refusePermissions(window.webContents.session);
  askWhereToSave(window);
  answerShortcuts(window);
  return window;
}

/** Refuses every address but the interface's; a link to another site goes to the browser. */
function keepInside(contents: WebContents, guard: Guard): void {
  const leave = (target: string) => {
    const request = shellRequest(target);
    if (request !== undefined) {
      // Only the error page may ask: a page of the interface that held such a link gets nothing.
      if (guard.interfaceUrl() === undefined) guard.asked(request);
    } else if (mayOpenOutside(target)) {
      void shell.openExternal(target);
    }
  };
  const refuseOutside = (event: Electron.Event, target: string) => {
    const home = guard.interfaceUrl();
    if (home !== undefined && staysInside(target, home)) return;
    event.preventDefault();
    leave(target);
  };
  contents.on('will-navigate', refuseOutside);
  contents.on('will-redirect', refuseOutside);
  // No second window, ever: what asked for one leaves, or is a request of the error page.
  contents.setWindowOpenHandler(({ url }) => {
    leave(url);
    return { action: 'deny' };
  });
  contents.on('will-attach-webview', (event) => event.preventDefault());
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
      defaultPath: join(folder, item.getFilename())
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
    if (action === 'reload') contents.reload();
    else if (action === 'full-screen') window.setFullScreen(!window.isFullScreen());
    else if (action === 'quit') app.quit();
    else if (action === 'zoom-reset') contents.setZoomLevel(0);
    else contents.setZoomLevel(zoomAfter(contents.getZoomLevel(), action));
  });
}
