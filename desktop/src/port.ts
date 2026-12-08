// Which port the control plane is asked to listen on.
//
// The interface keeps its settings (theme, language, layout) per address, so the port must be
// the same from one start to the next: 7900, or the next free one, then the one remembered.
import { createServer } from 'node:net';

export const FIRST_PORT = 7900;
/** How many ports after the first are tried before the choice is left to the system. */
const PORTS_TRIED = 20;
/** Asks the control plane to listen on a port the system chooses. */
export const ANY_PORT = 0;

/**
 * The port to ask for: the remembered one when it is free, else the first free one from 7900,
 * else any. Another program can still take the port before the control plane does: the control
 * plane then fails to start, and says so in its log.
 */
export async function choosePort(
  remembered: number | undefined,
  isFree: (port: number) => Promise<boolean>
): Promise<number> {
  const candidates = [
    ...(remembered === undefined ? [] : [remembered]),
    ...Array.from({ length: PORTS_TRIED }, (_, index) => FIRST_PORT + index)
  ];
  for (const port of candidates) {
    if (await isFree(port)) return port;
  }
  return ANY_PORT;
}

/** Whether nothing listens on this port of the loopback address: found by listening on it. */
export function portIsFree(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const probe = createServer();
    probe.once('error', () => resolve(false));
    probe.listen({ host: '127.0.0.1', port, exclusive: true }, () => {
      probe.close(() => resolve(true));
    });
  });
}
