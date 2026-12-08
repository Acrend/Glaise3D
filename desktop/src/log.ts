// The log of the window, and the size the logs are kept under.
import { appendFileSync, mkdirSync, renameSync, statSync } from 'node:fs';
import { dirname } from 'node:path';

/** A log that reached this size is set aside as `<name>.1` (replacing the one before) at start. */
const LOG_LIMIT_BYTES = 5 * 1024 * 1024;

/** Sets a log aside when it grew large, so that the logs never fill the disk. */
export function setAsideWhenLarge(file: string): void {
  try {
    if (statSync(file).size >= LOG_LIMIT_BYTES) renameSync(file, `${file}.1`);
  } catch {
    // No log yet, or one that cannot be moved: it is written after what is there.
  }
}

export type Log = (message: string) => void;

/** A log written line by line, each with its time. A log that cannot be written is not an error. */
export function openLog(file: string): Log {
  setAsideWhenLarge(file);
  return (message) => {
    try {
      mkdirSync(dirname(file), { recursive: true });
      appendFileSync(file, `${new Date().toISOString()} ${message}\n`);
    } catch {
      // The folder cannot be made or the disk is full: the window goes on without its log.
    }
  };
}
