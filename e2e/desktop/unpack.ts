// Runs once before the tests of the window: checks the AppImage of data/dist against its
// checksum and unpacks it. The tests start what it holds through its own entry point (AppRun),
// which needs no FUSE; `scripts/appimage-smoke.sh` is the test that runs the file itself.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { chmodSync, mkdtempSync, readdirSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const dist = fileURLToPath(new URL('../../data/dist/', import.meta.url));

export default function unpackTheAppImage() {
  if (process.env.GLAISE_WINDOW) return; // already unpacked, by whoever runs the tests
  const names = readdirSync(dist).filter((name) => /^Glaise3D-.*-x86_64\.AppImage$/.test(name));
  if (names.length !== 1) {
    throw new Error(
      `Expected one AppImage in ${dist}, found ${names.length}. ` +
        'Build it first: `task package:linux package:appimage`.',
    );
  }
  const file = join(dist, names[0]);
  const expected = readFileSync(`${file}.sha256`, 'utf8').split(/\s+/)[0];
  const found = createHash('sha256').update(readFileSync(file)).digest('hex');
  if (found !== expected) throw new Error(`${file} does not match its checksum`);

  const folder = mkdtempSync(join(tmpdir(), 'glaise-appimage-'));
  chmodSync(file, 0o755);
  execFileSync(file, ['--appimage-extract'], { cwd: folder, stdio: 'ignore' });
  process.env.GLAISE_WINDOW = join(folder, 'squashfs-root', 'AppRun');
}
