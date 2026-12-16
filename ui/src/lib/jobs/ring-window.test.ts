import { describe, expect, it } from 'vitest';
import { closeUp, dragged, gripPoint, halfTurn, settled } from './ring-window';
import type { RingWindow } from './topology';

const eye: RingWindow = {
  name: 'left eye',
  view: 6,
  drawing: 'contour',
  centre: [400, 500],
  axes: [50, 20],
  tilt: 0,
  grid: [8, 4],
  scales: [0.66, 1, 1.4],
  disabled: false
};

describe('correcting the window of a ring by hand', () => {
  it('moves the window with the pointer and keeps it on the view', () => {
    expect(dragged(eye, 'move', [410, 505], [420.04, 495]).centre).toEqual([410, 490]);
    expect(dragged(eye, 'move', [0, 0], [-900, 900]).centre).toEqual([0, 1024]);
  });

  it('resizes along the axes of a turned window', () => {
    const turned = { ...eye, tilt: 90 };
    // Turned by a quarter clockwise, its width points down the picture.
    expect(gripPoint(turned, 'width')[0]).toBeCloseTo(400);
    expect(gripPoint(turned, 'width')[1]).toBeCloseTo(550);
    expect(dragged(turned, 'width', [400, 550], [400, 560]).axes).toEqual([60, 20]);
    expect(dragged(eye, 'height', [400, 520], [470, 512]).axes).toEqual([50, 12]);
    expect(dragged(eye, 'height', [400, 520], [400, 100]).axes).toEqual([50, 3]);
  });

  it('turns clockwise when the handle above goes right', () => {
    const from = gripPoint(eye, 'turn', 10);
    expect(from).toEqual([400, 470]);
    expect(dragged(eye, 'turn', from, [430, 470]).tilt).toBe(45);
    expect(halfTurn(100)).toBe(-80);
    expect(halfTurn(-190)).toBe(-10);
  });

  it('sends what the worker accepts, and leaves the rest of the window alone', () => {
    expect(settled({ ...eye, axes: [900, 0.2], tilt: 12.34 })).toEqual({
      ...eye,
      axes: [400, 3],
      tilt: 12.3
    });
  });

  it('shows a close-up that holds the outermost ring and stays on the view', () => {
    const [left, top, side] = closeUp(eye);
    expect(side).toBe(280);
    expect([left, top]).toEqual([260, 360]);
    expect(closeUp({ ...eye, centre: [10, 1020] }).slice(0, 2)).toEqual([0, 744]);
  });
});
