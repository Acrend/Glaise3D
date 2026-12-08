// Builds the installer of the desktop application for Windows, on Windows: run by
// `task package:windows`, once `glaise.exe`, `glaise-mock-worker.exe` and the interface are
// built. It lays these files out as the window expects them (the layout of the Linux archive),
// runs electron-builder, then puts the installer and its checksum in data/dist/.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const desktop = fileURLToPath(new URL('..', import.meta.url));
const root = join(desktop, '..');
const version = readFileSync(join(root, 'version.txt'), 'utf8').trim();

// What the package carries beside the window.
const resources = join(desktop, 'resources');
rmSync(resources, { recursive: true, force: true });
mkdirSync(join(resources, 'bin'), { recursive: true });
for (const program of ['glaise.exe', 'glaise-mock-worker.exe']) {
  cpSync(join(root, 'target', 'release', program), join(resources, 'bin', program));
}
cpSync(join(root, 'ui', 'build'), join(resources, 'share', 'ui'), { recursive: true });
for (const notice of ['LICENSE', 'NOTICE']) cpSync(join(root, notice), join(resources, notice));

// electron-builder, run with this Node: its command is a script, which Windows does not start
// by itself.
const builder = dirname(createRequire(import.meta.url).resolve('electron-builder/package.json'));
rmSync(join(desktop, 'dist'), { recursive: true, force: true });
execFileSync(
  process.execPath,
  [
    join(builder, 'cli.js'),
    '--win',
    '--publish',
    'never',
    `--config.extraMetadata.version=${version}`
  ],
  // Not signed (ADR 0058): no certificate is looked for on the machine.
  { cwd: desktop, stdio: 'inherit', env: { ...process.env, CSC_IDENTITY_AUTO_DISCOVERY: 'false' } }
);

// The sources say 0.0.0: a released installer is named after the version of its tag.
const name = `Glaise3D-Setup-${version}.exe`;
const dist = join(root, 'data', 'dist');
mkdirSync(dist, { recursive: true });
cpSync(join(desktop, 'dist', name), join(dist, name));
const digest = createHash('sha256')
  .update(readFileSync(join(dist, name)))
  .digest('hex');
writeFileSync(join(dist, `${name}.sha256`), `${digest}  ${name}\n`);
console.log(`${join(dist, name)} (sha256 ${digest})`);
