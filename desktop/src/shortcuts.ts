// The keys the window answers itself. It has no menu bar (the interface is the whole window),
// so the few shortcuts a browser gives and that still make sense here are kept by hand.

export type Action = 'reload' | 'full-screen' | 'zoom-in' | 'zoom-out' | 'zoom-reset' | 'quit';

/** A key going down, as Electron describes it. */
export interface Key {
  key: string;
  control: boolean;
  alt: boolean;
  shift: boolean;
}

export function actionOf(pressed: Key): Action | undefined {
  if (pressed.alt) return undefined;
  const key = pressed.key.toLowerCase();
  if (!pressed.control) {
    if (key === 'f5') return 'reload';
    if (key === 'f11') return 'full-screen';
    return undefined;
  }
  if (key === 'r') return 'reload';
  if (key === 'q') return 'quit';
  if (key === '0') return 'zoom-reset';
  if (key === '-') return 'zoom-out';
  // The plus sign sits on the equals key of many keyboards.
  if (key === '+' || key === '=') return 'zoom-in';
  return undefined;
}

/** Half a zoom level per step, as browsers do, between a quarter and five times the size. */
export function zoomAfter(level: number, action: 'zoom-in' | 'zoom-out'): number {
  const next = level + (action === 'zoom-in' ? 0.5 : -0.5);
  return Math.min(9, Math.max(-7.5, next));
}
