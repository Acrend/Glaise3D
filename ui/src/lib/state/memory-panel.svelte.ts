import type { MemoryKind } from '../stage/memory';
import { system } from './system.svelte';

let preview = $state(false);
let highlight = $state<MemoryKind>();
let trigger: HTMLElement | undefined;
let timer: ReturnType<typeof setTimeout>;

function clearTimer() {
  clearTimeout(timer);
}

export const memoryPanel = {
  get open() {
    return system.panel === 'memory' || (system.panel === null && preview);
  },
  get pinned() {
    return system.panel === 'memory';
  },
  get highlight() {
    return highlight;
  },
  hover(kind: MemoryKind, button: HTMLElement, event: PointerEvent) {
    if (event.pointerType !== 'mouse' || system.panel === 'models') return;
    clearTimer();
    highlight = kind;
    if (memoryPanel.open) return;
    trigger = button;
    timer = setTimeout(() => {
      if (system.panel === null && !document.querySelector('dialog[open]')) preview = true;
    }, 140);
  },
  hold() {
    clearTimer();
  },
  leave() {
    clearTimer();
    if (preview) timer = setTimeout(() => memoryPanel.close(), 320);
  },
  select(kind?: MemoryKind) {
    highlight = kind;
  },
  pin(button?: HTMLElement, kind?: MemoryKind) {
    clearTimer();
    if (button) {
      trigger = button;
      highlight = kind;
    }
    preview = false;
    system.openPanel('memory');
  },
  unpin() {
    preview = true;
    system.closePanel('memory');
  },
  close(restoreFocus = false) {
    clearTimer();
    preview = false;
    highlight = undefined;
    system.closePanel('memory');
    if (restoreFocus && trigger?.getClientRects().length) trigger.focus({ preventScroll: true });
    trigger = undefined;
  }
};
