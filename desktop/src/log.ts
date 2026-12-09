// The log of the window, and the size the logs are kept under.
import { appendFileSync, fstatSync, mkdirSync, readSync, renameSync, statSync } from 'node:fs';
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

/** How much of the end of a log is read to find why a program ended. */
const LAST_WORDS_BYTES = 16 * 1024;

/**
 * The error a program ended on, if it wrote one after `from` in the log it was given, open as
 * `log`: the control plane ends on a line that starts with "Error:". The log is read through
 * the very file the program wrote to, not through its path, which may name another file by now
 * (a log set aside). Nothing when it wrote no such line, or when the log cannot be read.
 */
export function lastError(log: number, from: number): string | undefined {
  try {
    const size = fstatSync(log).size;
    const start = Math.max(from, size - LAST_WORDS_BYTES);
    if (size <= start) return undefined;
    const written = Buffer.alloc(size - start);
    const read = readSync(log, written, 0, written.length, start);
    return errorIn(written.subarray(0, read).toString('utf8'), start > from);
  } catch {
    return undefined;
  }
}

/**
 * The last line of a text that starts with "Error:", without those words. A text `clipped` at
 * its start begins anywhere in a line: what comes before its first end of line is no line.
 */
export function errorIn(text: string, clipped = false): string | undefined {
  const whole = clipped ? text.slice(text.indexOf('\n') + 1 || text.length) : text;
  const errors = whole.split(/\r?\n/).filter((line) => line.startsWith('Error: '));
  return errors.at(-1)?.slice('Error: '.length).trim() || undefined;
}
