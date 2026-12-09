// Where the application keeps what it writes, on each system.
import { posix, win32 } from 'node:path';

/** What the places depend on: given, not read here, so that each system can be tested on any. */
export interface System {
  platform: NodeJS.Platform;
  env: Record<string, string | undefined>;
  home: string;
  /** The folder the application was started from, for a library given as a relative path. */
  cwd: string;
}

/**
 * The library of the demo: a folder of its own, so that simulated results never mix with real
 * ones. It is the folder the demo of the Linux archive uses. `GLAISE_DATA_DIR` chooses another.
 */
export function demoLibrary(system: System): string {
  const path = system.platform === 'win32' ? win32 : posix;
  const chosen = system.env.GLAISE_DATA_DIR;
  if (chosen) return path.resolve(system.cwd, chosen);
  if (system.platform === 'win32') {
    const local = system.env.LOCALAPPDATA || path.join(system.home, 'AppData', 'Local');
    return path.join(local, 'Glaise3D-demo');
  }
  const data = system.env.XDG_DATA_HOME || path.join(system.home, '.local', 'share');
  return path.join(data, 'glaise3d-demo');
}

/** The name of a program of the package on this system. */
export function programName(name: string, platform: NodeJS.Platform): string {
  return platform === 'win32' ? `${name}.exe` : name;
}
