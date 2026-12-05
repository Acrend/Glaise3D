// Whether this browser may use the API (ADR 0027). On its own machine the control plane asks for
// nothing and the gate is `open`. Reached from another machine with a token set, it is `locked`
// until the token is given, then `granted` for as long as the session lasts. Nothing is loaded
// and no event stream is open unless the gate is open or granted.
import type { AccessState } from '../api/types';

export type AccessStatus = 'unknown' | 'open' | 'locked' | 'granted';

let status = $state<AccessStatus>('unknown');

export const access = {
  /** `unknown` until the control plane has answered `GET /api/v1/access`. */
  get status() {
    return status;
  },

  /** True when the control plane asks for a token, so a browser can be locked again. */
  get required() {
    return status === 'locked' || status === 'granted';
  },

  /** True when the rest of the API may be called. */
  get inside() {
    return status === 'open' || status === 'granted';
  },

  /** Takes what `GET /api/v1/access` answered. */
  settle(state: AccessState) {
    status = !state.required ? 'open' : state.granted ? 'granted' : 'locked';
  },

  /** The right token was given: the browser now holds a session. */
  enter() {
    status = 'granted';
  },

  /**
   * The session is gone: this browser ended it, or a request was refused for want of one (the
   * control plane restarted, or the oldest of too many sessions was dropped).
   */
  lock() {
    status = 'locked';
  }
};
