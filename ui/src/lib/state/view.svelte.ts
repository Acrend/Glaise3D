// Which screen is shown: the studio, where things are made, or the library, where they are
// found again. The choice lives in the fragment of the address (`#library`), so that the Back
// button and a reload behave as people expect, with no router and no second page to serve.

export type View = 'studio' | 'library';

const HASHES: Record<View, string> = { studio: '#studio', library: '#library' };

/** The screen an address fragment names; anything unknown is the studio. */
export function viewOfHash(hash: string): View {
  return hash === HASHES.library ? 'library' : 'studio';
}

let current = $state<View>('studio');

export const view = {
  get current() {
    return current;
  },

  /** The address of a screen, for links. */
  href(target: View): string {
    return HASHES[target];
  },

  /** Goes to a screen as a click on its link would. */
  show(target: View) {
    current = target;
    if (location.hash !== HASHES[target]) location.hash = HASHES[target];
  },

  /** Follows the address from now on. Returns a function that stops. */
  start(): () => void {
    const follow = () => (current = viewOfHash(location.hash));
    follow();
    window.addEventListener('hashchange', follow);
    return () => window.removeEventListener('hashchange', follow);
  }
};
