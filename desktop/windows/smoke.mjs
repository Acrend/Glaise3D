// Smoke test of the desktop application on Windows, run by `task test:windows:window` after
// `task package:windows`: the application that the installer holds (desktop/dist/win-unpacked)
// is started with a library of its own, must show that its control plane reaches the six
// simulated workers, is closed as its close button closes it and must leave no process; then it
// is started again and killed, and must leave none either. The installer itself is not run here.
import { execFileSync, spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

const application = fileURLToPath(new URL('../dist/win-unpacked/Glaise3D.exe', import.meta.url));
const OURS = ['Glaise3D.exe', 'glaise.exe', 'glaise-mock-worker.exe'];

/** The processes of the application that run, as `name (pid)`. */
function running() {
  const table = execFileSync('tasklist', ['/FO', 'CSV', '/NH'], { encoding: 'utf8' });
  return table
    .split(/\r?\n/)
    .map((line) => line.split('","').map((cell) => cell.replaceAll('"', '')))
    .filter(([name]) => OURS.includes(name))
    .map(([name, pid]) => `${name} (${pid})`);
}

async function until(what, check, seconds) {
  const deadline = Date.now() + seconds * 1000;
  for (;;) {
    const result = await check();
    if (result) return result;
    if (Date.now() > deadline) throw new Error(`Windows smoke test: ${what}`);
    await sleep(500);
  }
}

/** Starts the application in a new home, and waits until its six workers are reached. */
async function start() {
  const home = mkdtempSync(join(tmpdir(), 'glaise-window-'));
  const library = join(home, 'library');
  const window = spawn(application, [`--user-data-dir=${join(home, 'profile')}`], {
    env: { ...process.env, GLAISE_DATA_DIR: library, GLAISE_MOCK_SPEED: '0.2' },
    stdio: 'ignore'
  });
  const log = join(library, 'logs', 'window.log');
  const read = () => (existsSync(log) ? readFileSync(log, 'utf8') : '');
  try {
    const url = await until(
      'the window did not say that its control plane listens',
      () => read().match(/the control plane listens on (http:\/\/127\.0\.0\.1:\d+)/)?.[1],
      60
    );
    await until(
      'the control plane did not reach the six workers',
      async () => {
        const system = await fetch(`${url}/api/v1/system`).then((answer) => answer.json());
        return system.mode === 'demo' && system.workers.filter((w) => w.reachable).length === 6;
      },
      60
    );
  } catch (error) {
    console.error(read());
    const controlPlaneLog = join(library, 'logs', 'glaise.log');
    if (existsSync(controlPlaneLog)) console.error(readFileSync(controlPlaneLog, 'utf8'));
    throw error;
  }
  return { window, read };
}

const noneRuns = (what) =>
  until(`${what}: ${running().join(', ')}`, () => running().length === 0, 30);

if (running().length > 0) throw new Error(`already running before the test: ${running()}`);

// Closed as the close button does it: `taskkill` without /F asks the window to close.
const first = await start();
console.log('Windows smoke test: the window started its control plane, six workers reached');
execFileSync('taskkill', ['/PID', String(first.window.pid)]);
await noneRuns('processes are left after the window was closed');
if (!/ stopped\r?\n$/.test(first.read()))
  throw new Error('the window did not stop its control plane');
console.log('Windows smoke test: closing the window stops everything');

// Killed: the control plane sees its pipe close, stops its workers and ends.
const second = await start();
execFileSync('taskkill', ['/F', '/PID', String(second.window.pid)]);
await noneRuns('processes outlived a window that was killed');
console.log('Windows smoke test: nothing outlives a killed window');
