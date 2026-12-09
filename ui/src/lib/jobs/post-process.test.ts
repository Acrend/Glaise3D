import { describe, expect, it } from 'vitest';
import {
  DEFAULT_POST_PROCESS,
  moved,
  postProcessKey,
  postProcessKeyOf,
  postProcessOf,
  runnable,
  tickedSteps,
  toggled,
  withPostProcessKey,
  type PostAbilities
} from './post-process';

const order = (post: readonly { step: string }[]) => post.map((entry) => entry.step).join(',');
const everything: PostAbilities = { head: true, repaint: true, project: true };

describe('the list of post-process steps', () => {
  it('holds the three steps, the 2D projection alone ticked by default', () => {
    expect(order(DEFAULT_POST_PROCESS)).toBe('2d,head,3d');
    expect(tickedSteps(DEFAULT_POST_PROCESS)).toEqual(['2d']);
  });

  it('ticks a step where it stands, without touching the list it was given', () => {
    const next = toggled(DEFAULT_POST_PROCESS, '3d', true);
    expect(order(next)).toBe('2d,head,3d');
    expect(tickedSteps(next)).toEqual(['2d', '3d']);
    expect(tickedSteps(toggled(next, '2d', false))).toEqual(['3d']);
    expect(tickedSteps(DEFAULT_POST_PROCESS)).toEqual(['2d']);
  });

  it('moves a row up or down, and leaves it where it is at the end of the list', () => {
    const down = moved(DEFAULT_POST_PROCESS, '2d', 1);
    expect(order(down)).toBe('head,2d,3d');
    expect(order(moved(down, '3d', -1))).toBe('head,3d,2d');
    expect(order(moved(DEFAULT_POST_PROCESS, '2d', -1))).toBe('2d,head,3d');
    expect(order(moved(DEFAULT_POST_PROCESS, '3d', 1))).toBe('2d,head,3d');
    // A tick moves with its row.
    expect(tickedSteps(moved(toggled(DEFAULT_POST_PROCESS, '3d', true), '3d', -1))).toEqual([
      '2d',
      '3d'
    ]);
    expect(order(DEFAULT_POST_PROCESS)).toBe('2d,head,3d');
  });

  it('moves a row past the rows a form does not show', () => {
    // No worker draws heads: the form shows 2D and 3D, and one press trades their places.
    const shown = ['2d', '3d'] as const;
    expect(order(moved(DEFAULT_POST_PROCESS, '3d', -1, shown))).toBe('3d,head,2d');
    expect(order(moved(DEFAULT_POST_PROCESS, '2d', 1, shown))).toBe('3d,head,2d');
    expect(order(moved(DEFAULT_POST_PROCESS, '2d', -1, shown))).toBe('2d,head,3d');
  });
});

describe('what can run', () => {
  const all = withPostProcessKey(DEFAULT_POST_PROCESS, 'head,3d,2d');

  it('keeps every step the workers offer, in the order asked', () => {
    expect(tickedSteps(runnable(all, everything))).toEqual(['head', '3d', '2d']);
    expect(order(runnable(all, everything))).toBe('head,3d,2d');
  });

  it('unticks a step that no worker offers', () => {
    expect(tickedSteps(runnable(all, { ...everything, head: false }))).toEqual(['3d', '2d']);
    expect(tickedSteps(runnable(all, { ...everything, repaint: false }))).toEqual(['head', '2d']);
  });

  it('runs the 2D projection first or not at all, and one job, with an older 3D worker', () => {
    const older = { ...everything, project: false };
    expect(tickedSteps(runnable(all, older))).toEqual(['head']);
    const front = withPostProcessKey(DEFAULT_POST_PROCESS, '2d,3d,head');
    expect(tickedSteps(runnable(front, older))).toEqual(['2d', '3d']);
    expect(tickedSteps(runnable(DEFAULT_POST_PROCESS, older))).toEqual(['2d']);
  });

  it('is the 2D projection alone where nothing can follow the model', () => {
    const nothing = { head: false, repaint: false, project: false };
    expect(tickedSteps(runnable(all, nothing))).toEqual(['2d']);
    expect(tickedSteps(runnable(withPostProcessKey(all, '3d'), nothing))).toEqual([]);
  });
});

describe('a list read back', () => {
  it('keeps its order and its ticks', () => {
    const saved = JSON.parse(JSON.stringify(withPostProcessKey(DEFAULT_POST_PROCESS, '3d,2d')));
    expect(order(postProcessOf(saved))).toBe('3d,2d,head');
    expect(tickedSteps(postProcessOf(saved))).toEqual(['3d', '2d']);
  });

  it('drops what is not a step, keeps each step once and adds the missing ones unticked', () => {
    const saved = [{ step: '3d', on: true }, { step: 'x', on: true }, null, { step: '3d' }];
    const read = postProcessOf(saved);
    expect(order(read)).toBe('3d,2d,head');
    expect(tickedSteps(read)).toEqual(['3d']);
    expect(tickedSteps(postProcessOf([{ step: '2d', on: 'yes' }]))).toEqual([]);
  });

  it('reads the flags of options saved before the list', () => {
    expect(tickedSteps(postProcessOf(undefined))).toEqual(['2d']);
    expect(tickedSteps(postProcessOf(undefined, { reproject: false }))).toEqual([]);
    expect(tickedSteps(postProcessOf(undefined, { headProject: true }))).toEqual(['head']);
    expect(tickedSteps(postProcessOf(undefined, { repaint: true }))).toEqual(['3d']);
    const onTop = postProcessOf(undefined, { repaint: true, repaintOnTop: true });
    expect(tickedSteps(onTop)).toEqual(['3d', '2d']);
  });
});

describe('the key a preset keeps', () => {
  it('names the ticked steps in their order', () => {
    expect(postProcessKey(DEFAULT_POST_PROCESS)).toBe('2d');
    expect(postProcessKey(withPostProcessKey(DEFAULT_POST_PROCESS, ''))).toBe('');
    const post = withPostProcessKey(DEFAULT_POST_PROCESS, 'head,2d');
    expect(postProcessKey(post)).toBe('head,2d');
    expect(order(post)).toBe('head,2d,3d');
  });

  it('is read back with known steps only, each once', () => {
    expect(postProcessKeyOf('3d,x,2d,3d')).toBe('3d,2d');
    expect(postProcessKeyOf('')).toBe('');
    expect(postProcessKeyOf('foo')).toBeUndefined();
    expect(postProcessKeyOf(3)).toBeUndefined();
  });
});
