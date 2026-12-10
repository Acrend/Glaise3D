// Starts and stops the control plane (`glaise`), a process of its own.
//
// The window shows only the control plane it started. Asking a port is no proof: another
// Glaise3D may be the one that answers there. So the control plane says itself where it listens,
// in a file whose path is new for each start (`--ready-file`), and it is stopped by closing the
// pipe that is its standard input (`--stop-when-stdin-closes`): the one clean stop Windows
// offers, and one that also happens by itself when the window dies.
import { spawn, type ChildProcess } from 'node:child_process';
import { closeSync, fstatSync, openSync, readFileSync, rmSync } from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';
import { lastError } from './log.js';
import type { Launch } from './places.js';

export interface Start {
  /** The `glaise` executable of the package. */
  program: string;
  /** The simulated workers, or the real ones from the engines installed on this machine. */
  launch: Launch;
  /** The built interface, served by the control plane. */
  uiDir: string;
  /** The library: the database, the files of every job, the logs. */
  dataDir: string;
  /** The port to listen on, on the loopback address; 0 leaves the choice to the system. */
  port: number;
  /** Where the control plane says that it listens. A new path for each start. */
  readyFile: string;
  /** Where everything the control plane prints goes. */
  logFile: string;
}

export interface ControlPlane {
  /** The address of the interface, once the control plane says that it listens. */
  listening: Promise<string>;
  /**
   * Settles when the process has ended, asked or not, or could not be run at all. Gives the
   * error it ended on when it ended by itself, on an error, and wrote which one in its log: its
   * own sentence, to show to the user.
   */
  ended: Promise<string | undefined>;
  /**
   * Asks for a clean stop and waits for the end; kills a process that does not end, and says
   * which of the two happened. May be called at any time, and more than once: a control plane
   * that was still starting stops too. Fails when the process is still there after it was
   * killed: whoever started it must then not start another.
   */
  stop(): Promise<Stopped>;
}

export type Stopped = 'ended by itself' | 'killed';

/** Why no control plane came up. */
export class StartFailed extends Error {}

/** How long a control plane may take to say that it listens. */
const START_PATIENCE_MS = 20_000;
/** How long it may take to stop its workers and end, once asked. */
const STOP_PATIENCE_MS = 10_000;
/** How long a process that was killed may take to be gone. */
const KILL_PATIENCE_MS = 5_000;
const READY_POLL_MS = 100;

/**
 * Starts the control plane and returns at once: what is returned can be stopped while the
 * control plane is still starting, as when the window is closed in its first second.
 */
export function startControlPlane(start: Start, patienceMs = START_PATIENCE_MS): ControlPlane {
  // The output goes straight to a file: no pipe to empty, and the log outlives the window. The
  // file stays open here until the process has ended, to read what it wrote there last.
  const log = openSync(start.logFile, 'a+');
  let child: ChildProcess;
  let logFrom: number;
  try {
    logFrom = fstatSync(log).size;
    child = spawn(
      start.program,
      [
        'serve',
        `--launch=${start.launch}`,
        `--listen=127.0.0.1:${start.port}`,
        `--data-dir=${start.dataDir}`,
        `--ui-dir=${start.uiDir}`,
        `--ready-file=${start.readyFile}`,
        '--stop-when-stdin-closes'
      ],
      {
        stdio: ['pipe', log, log],
        windowsHide: true,
        // On Windows, Node ends its children with itself, at once. Set apart, the control plane
        // outlives a window that crashed just long enough to see its pipe close and stop its
        // workers cleanly. On Linux it would only take it out of the terminal's reach.
        detached: process.platform === 'win32'
      }
    );
  } catch (error) {
    closeSync(log);
    throw error;
  }

  let over = false;
  let notRun: Error | undefined;
  let stopping: Promise<Stopped> | undefined;
  const ended = new Promise<string | undefined>((resolve) => {
    const end = (said?: string) => {
      if (over) return;
      over = true;
      closeSync(log);
      resolve(said);
    };
    // A process that was asked to stop, or that a signal ended, did not end on an error of its
    // own: whatever its log holds is not why it ended. The process has written everything by
    // the time it has exited: its output is the file itself, not a pipe.
    child.once('exit', (code) =>
      end(
        stopping === undefined && code !== null && code !== 0 ? lastError(log, logFrom) : undefined
      )
    );
    child.on('error', (error) => {
      // A program that could not be run at all (missing, not executable) has no process and
      // never "exits": this error is its end, and the reason to tell. Any later error (a signal
      // that could not be sent) ends nothing.
      if (child.pid !== undefined) return;
      notRun = error;
      end();
    });
  });
  // Closing a pipe whose reader is gone is an error nobody needs to hear about.
  child.stdin?.on('error', () => {});

  const endsWithin = async (patienceMs: number): Promise<boolean> => {
    const patience = new AbortController();
    const late = sleep(patienceMs, 'late', { signal: patience.signal }).catch(() => 'late');
    const first = await Promise.race([ended.then(() => 'ended'), late]);
    patience.abort();
    return first === 'ended';
  };
  const stop = () => {
    stopping ??= (async () => {
      child.stdin?.end();
      let how: Stopped = 'ended by itself';
      if (!(await endsWithin(STOP_PATIENCE_MS))) {
        how = 'killed';
        child.kill('SIGKILL');
        if (!(await endsWithin(KILL_PATIENCE_MS))) {
          throw new Error(`the control plane (process ${child.pid}) is still there, though killed`);
        }
      }
      rmSync(start.readyFile, { force: true });
      return how;
    })();
    // Whoever asks twice may only wait for one of the answers.
    stopping.catch(() => {});
    return stopping;
  };

  const listening = (async () => {
    const deadline = Date.now() + patienceMs;
    while (!over && stopping === undefined && Date.now() < deadline) {
      const listen = child.pid === undefined ? undefined : readReady(start.readyFile, child.pid);
      if (listen !== undefined) return `http://${listen}`;
      await sleep(READY_POLL_MS);
    }
    if (notRun !== undefined) throw new StartFailed(`${start.program} could not be run: ${notRun}`);
    if (over) throw new StartFailed('the control plane ended before it listened');
    if (stopping !== undefined) throw new StartFailed('stopped before the control plane listened');
    throw new StartFailed(
      `the control plane did not say that it listens within ${patienceMs / 1000} seconds`
    );
  })();
  // Whoever stops a control plane that is starting may not be waiting for this any more.
  listening.catch(() => {});

  return { listening, ended, stop };
}

function readReady(file: string, pid: number): string | undefined {
  try {
    return parseReady(readFileSync(file, 'utf8'), pid);
  } catch {
    return undefined; // not written yet
  }
}

/**
 * The address in a ready file (`{"listen":"127.0.0.1:7900","pid":4242}`), if the file was
 * written by the process started here and names a loopback address, as asked.
 */
export function parseReady(text: string, pid: number): string | undefined {
  let ready: { listen?: unknown; pid?: unknown } | null;
  try {
    ready = JSON.parse(text);
  } catch {
    return undefined;
  }
  if (ready?.pid !== pid || typeof ready.listen !== 'string') return undefined;
  return /^127\.0\.0\.1:\d{1,5}$/.test(ready.listen) ? ready.listen : undefined;
}
