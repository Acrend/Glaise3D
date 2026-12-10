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

/** How the control plane starts its workers: simulated, or the real ones from their engines. */
export type Launch = 'demo' | 'local';

/** What decides the launch, beside the system. */
export interface Machine {
  /** The arguments the application was started with. */
  argv: readonly string[];
  /** Whether the package carries the code of the real workers (`share/glaise3d/workers`). */
  carriesWorkers: boolean;
  /** Whether this machine has an NVIDIA driver (`/proc/driver/nvidia/version`). */
  hasNvidiaDriver: boolean;
}

/**
 * The real workers when the package carries them and the machine has an NVIDIA driver to run
 * them (ADR 0063): their engines are then installed from the Models window. The demo otherwise,
 * and whenever it is asked for, by `--demo` or `GLAISE_DESKTOP_LAUNCH=demo`; `local` there asks
 * for the real workers on a machine where the driver was not found.
 */
export function chooseLaunch(system: System, machine: Machine): Launch {
  const asked = system.env.GLAISE_DESKTOP_LAUNCH;
  if (machine.argv.includes('--demo') || asked === 'demo') return 'demo';
  if (!machine.carriesWorkers || system.platform !== 'linux') return 'demo';
  return asked === 'local' || machine.hasNvidiaDriver ? 'local' : 'demo';
}

/**
 * The library: the database, the files of every job, the logs. The demo keeps one of its own,
 * so that simulated results never mix with real ones; it is the folder the demo of the Linux
 * archive uses. `GLAISE_DATA_DIR` chooses another.
 */
export function library(system: System, launch: Launch): string {
  const path = system.platform === 'win32' ? win32 : posix;
  const chosen = system.env.GLAISE_DATA_DIR;
  if (chosen) return path.resolve(system.cwd, chosen);
  const suffix = launch === 'demo' ? '-demo' : '';
  if (system.platform === 'win32') {
    const local = system.env.LOCALAPPDATA || path.join(system.home, 'AppData', 'Local');
    return path.join(local, `Glaise3D${suffix}`);
  }
  const data = system.env.XDG_DATA_HOME || path.join(system.home, '.local', 'share');
  return path.join(data, `glaise3d${suffix}`);
}

/** The name of a program of the package on this system. */
export function programName(name: string, platform: NodeJS.Platform): string {
  return platform === 'win32' ? `${name}.exe` : name;
}
