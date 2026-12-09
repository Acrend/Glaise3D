// What the window remembers from one start to the next: the port of the interface.
import { mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';

export interface Remembered {
  port?: number;
}

/** Reads the file. A missing or damaged file remembers nothing: it is no reason not to start. */
export function readRemembered(file: string): Remembered {
  try {
    return parseRemembered(readFileSync(file, 'utf8'));
  } catch {
    return {};
  }
}

export function parseRemembered(text: string): Remembered {
  let read: unknown;
  try {
    read = JSON.parse(text);
  } catch {
    return {};
  }
  const port = (read as Remembered | null)?.port;
  const usable = typeof port === 'number' && Number.isInteger(port) && port >= 1024 && port < 65536;
  return usable ? { port } : {};
}

/**
 * Writes the file, whole or not at all: written beside, then given its name, so that a write cut
 * short leaves what was remembered before.
 */
export function writeRemembered(file: string, remembered: Remembered): void {
  mkdirSync(dirname(file), { recursive: true });
  const beside = `${file}.new`;
  writeFileSync(beside, `${JSON.stringify(remembered)}\n`);
  renameSync(beside, file);
}
