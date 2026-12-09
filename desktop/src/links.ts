// Where the window may go. It shows the interface of the control plane it started and nothing
// else: every other address is refused, and a link to another site goes to the system's browser.

/** Whether an address belongs to the interface: same scheme, same host, same port. */
export function staysInside(target: string, interfaceUrl: string): boolean {
  try {
    return new URL(target).origin === new URL(interfaceUrl).origin;
  } catch {
    return false;
  }
}

/**
 * Whether a request of the page goes to the control plane: its pages and its API, or a socket
 * opened on the same host and port. Every other request of the window is cancelled.
 */
export function reachesInterface(target: string, interfaceUrl: string): boolean {
  try {
    const asked = new URL(target);
    const plain = asked.protocol === 'http:' || asked.protocol === 'ws:';
    return plain && asked.host === new URL(interfaceUrl).host;
  } catch {
    return false;
  }
}

/** Whether an address may be handed to the system's browser: a web page, nothing else. */
export function mayOpenOutside(target: string): boolean {
  try {
    const { protocol } = new URL(target);
    return protocol === 'http:' || protocol === 'https:';
  } catch {
    return false;
  }
}

/**
 * Where the two links of the error page point. The page has no access to the application: its
 * links ask for a new window, which is refused like any other, and the address is read as a
 * request. The `.invalid` names are reserved: no site can ever answer there.
 */
export const SHELL_LINK = 'https://window.glaise3d.invalid/';
export type ShellRequest = 'open-logs' | 'try-again';

export function shellRequest(target: string): ShellRequest | undefined {
  if (!target.startsWith(SHELL_LINK)) return undefined;
  const asked = target.slice(SHELL_LINK.length);
  return asked === 'open-logs' || asked === 'try-again' ? asked : undefined;
}
