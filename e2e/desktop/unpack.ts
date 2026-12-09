// Runs once before the tests of the window: checks the AppImage of data/dist against its
// checksum and unpacks it. The tests start what it holds through its own entry point (AppRun),
// which needs no FUSE; `scripts/appimage-smoke.sh` is the test that runs the file itself.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { chmodSync, existsSync, mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const dist = fileURLToPath(new URL('../../data/dist/', import.meta.url));

export default function unpackTheAppImage() {
  if (process.env.GLAISE_WINDOW) return; // already unpacked, by whoever runs the tests
  // The file of this version, as the build names it: data/dist may hold those of other versions.
  const version = readFileSync(new URL('../../version.txt', import.meta.url), 'utf8').trim();
  const file = join(dist, `Glaise3D-${version}-x86_64.AppImage`);
  if (!existsSync(file)) {
    throw new Error(`${file} is missing. Build it first: \`task package:linux package:appimage\`.`);
  }
  const expected = readFileSync(`${file}.sha256`, 'utf8').split(/\s+/)[0];
  const found = createHash('sha256').update(readFileSync(file)).digest('hex');
  if (found !== expected) throw new Error(`${file} does not match its checksum`);

  const folder = mkdtempSync(join(tmpdir(), 'glaise-appimage-'));
  chmodSync(file, 0o755);
  execFileSync(file, ['--appimage-extract'], { cwd: folder, stdio: 'ignore' });
  process.env.GLAISE_WINDOW = join(folder, 'squashfs-root', 'AppRun');
}
