// The Hugging Face token of the workers: whether one is set and where it comes from. The token
// itself is never given back by the control plane, so it is never held here after saving.
import { api } from '../api/client';
import type { HuggingFaceState } from '../api/types';

let current = $state<HuggingFaceState>();
let opened = $state(false);
let revealed = $state(0);

/** A token has no whitespace and is not empty: what the control plane accepts. */
export function validToken(token: string): boolean {
  return token !== '' && !/\s/u.test(token);
}

export const huggingFace = {
  /** Undefined until the control plane has answered. */
  get state() {
    return current;
  },

  /** Whether the section of the Models window is open. */
  get open() {
    return opened;
  },
  set open(value: boolean) {
    opened = value;
  },

  /** Counts the requests to show the section: the component scrolls to it at each one. */
  get revealed() {
    return revealed;
  },

  /** Opens the section and asks for it to be brought into view (from a failed download). */
  reveal() {
    opened = true;
    revealed += 1;
  },

  async load(failure: string) {
    current = await api.huggingFace(failure);
  },

  async save(token: string, failure: string) {
    current = await api.setHuggingFaceToken(token, failure);
  },

  async remove(failure: string) {
    current = await api.removeHuggingFaceToken(failure);
  }
};
