// What is done to the textures of a model once it is made (ADR 0060):
// - 2D: the picture projected onto what it sees, a sharp front;
// - head: the head cut off, drawn again sharp and laid back (ADR 0055);
// - 3D: every side painted again by UltraTex or MV-Adapter.
// Each is ticked or not, and the ticked ones run in the order of the list. Every step starts
// from the model the step before it wrote and leaves a version of its own, so the order decides
// what covers what: the last step has the last word where two of them reach the same surface.
//
// Everything here is pure and never changes a list in place: the forms share their defaults.

export type PostStep = '2d' | 'head' | '3d';
export const POST_STEPS: readonly PostStep[] = ['2d', 'head', '3d'];

/** One row of the list. The three steps are always in it: a row keeps its place when unticked. */
export interface PostEntry {
  readonly step: PostStep;
  readonly on: boolean;
}
export type PostProcess = readonly PostEntry[];

export const DEFAULT_POST_PROCESS: PostProcess = [
  { step: '2d', on: true },
  { step: 'head', on: false },
  { step: '3d', on: false }
];

function isStep(value: unknown): value is PostStep {
  return POST_STEPS.some((step) => step === value);
}

/** The steps that run, in their order. */
export function tickedSteps(post: PostProcess): PostStep[] {
  return post.filter((entry) => entry.on).map((entry) => entry.step);
}

export function toggled(post: PostProcess, step: PostStep, on: boolean): PostEntry[] {
  return post.map((entry) => (entry.step === step ? { step, on } : entry));
}

/**
 * `step` moved one row up (`by` -1) or down (+1) among the rows `shown`: it trades places with
 * the nearest shown row on that side, so a row the form does not show is never in the way.
 * Unchanged when there is no such row.
 */
export function moved(
  post: PostProcess,
  step: PostStep,
  by: -1 | 1,
  shown: readonly PostStep[] = POST_STEPS
): PostEntry[] {
  const from = post.findIndex((entry) => entry.step === step);
  const hidden = (entry: PostEntry | undefined) => !!entry && !shown.includes(entry.step);
  let to = from + by;
  while (hidden(post[to])) to += by;
  const [moving, other] = [post[from], post[to]];
  if (!moving || !other) return [...post];
  return post.map((entry, index) => (index === from ? other : index === to ? moving : entry));
}

/** What the workers of this machine can do after a model. */
export interface PostAbilities {
  /** The three jobs of the head (ADR 0055). */
  head: boolean;
  /** The 3D repaint. */
  repaint: boolean;
  /** The 2D projection as a job of its own, on a model that exists. */
  project: boolean;
}

/**
 * The list as it can run: a step no worker offers is unticked.
 *
 * The 2D projection always can when it is the first step, because the generation does it while
 * it bakes. A 3D worker from before ADR 0060 has no job for it (`project` is false), and hands
 * the picture on after a generation only: the 2D projection then runs first or not at all, and
 * one job follows the model at most, as before the list.
 */
export function runnable(post: PostProcess, can: PostAbilities): PostEntry[] {
  const offered = (step: PostStep) => step === '2d' || (step === 'head' ? can.head : can.repaint);
  const wanted = tickedSteps(post).filter(offered);
  const kept = can.project
    ? wanted
    : [
        ...wanted.slice(0, 1).filter((step) => step === '2d'),
        ...wanted.filter((step) => step !== '2d').slice(0, 1)
      ];
  return post.map(({ step }) => ({ step, on: kept.includes(step) }));
}

/** The projection as the options kept it before the list: one at a time (ADR 0055). */
export interface LegacyProjection {
  reproject?: unknown;
  headProject?: unknown;
  repaint?: unknown;
  repaintOnTop?: unknown;
}

/**
 * A saved list read back, every step once. Options saved before the list are read from their
 * flags, with the same result: a 3D repaint "with the 2D projection on top" becomes the repaint
 * then the projection.
 */
export function postProcessOf(saved: unknown, legacy?: LegacyProjection | null): PostEntry[] {
  if (Array.isArray(saved)) {
    const read: PostEntry[] = [];
    for (const entry of saved as ({ step?: unknown; on?: unknown } | null)[]) {
      const step = entry?.step;
      if (isStep(step) && !read.some((kept) => kept.step === step)) {
        read.push({ step, on: entry?.on === true });
      }
    }
    const missing = POST_STEPS.filter((step) => !read.some((kept) => kept.step === step));
    return [...read, ...missing.map((step) => ({ step, on: false }))];
  }
  if (legacy?.repaint === true && legacy.repaintOnTop === true) {
    return withPostProcessKey(DEFAULT_POST_PROCESS, '3d,2d');
  }
  if (legacy?.repaint === true) return ticking(['3d']);
  if (legacy?.headProject === true) return ticking(['head']);
  return ticking(legacy?.reproject === false ? [] : ['2d']);
}

/** The usual order of the rows, with exactly `steps` ticked. */
function ticking(steps: readonly PostStep[]): PostEntry[] {
  return DEFAULT_POST_PROCESS.map(({ step }) => ({ step, on: steps.includes(step) }));
}

/** The ticked steps in their order as one value, which a preset keeps and compares: `3d,2d`. */
export function postProcessKey(post: PostProcess): string {
  return tickedSteps(post).join(',');
}

/** A key read back from what the browser kept: known steps only, each once. */
export function postProcessKeyOf(raw: unknown): string | undefined {
  if (typeof raw !== 'string') return undefined;
  const steps = [...new Set(raw.split(',').filter(isStep))];
  // Words that name no step are not "no step": the key is read as not kept at all.
  return raw !== '' && steps.length === 0 ? undefined : steps.join(',');
}

/** The list with the steps of `key` ticked, first and in its order; the others follow, unticked. */
export function withPostProcessKey(post: PostProcess, key: string): PostEntry[] {
  const asked = (postProcessKeyOf(key) ?? '').split(',').filter(isStep);
  const others = post.filter((entry) => !asked.includes(entry.step));
  return [
    ...asked.map((step) => ({ step, on: true })),
    ...others.map(({ step }) => ({ step, on: false }))
  ];
}
