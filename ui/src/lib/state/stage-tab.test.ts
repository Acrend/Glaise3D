import { describe, expect, it } from 'vitest';
import type { Job } from '../api/types';
import { RIG_TASK, SHAPE_TASK } from '../jobs/params';
import { stageTab } from './stage-tab.svelte';

const job = (id: string, task: string): Job => ({
  id,
  task,
  worker: 'demo',
  params: {},
  creation: '1',
  created_at: 1,
  state: 'succeeded'
});

describe('stage tab', () => {
  const model = job('2', SHAPE_TASK);
  const other = job('3', SHAPE_TASK);
  const rig = job('4', RIG_TASK);

  it('shows a model in the rig tab while it stays selected after that tab was opened on it', () => {
    expect(stageTab.of(model)).toBe('model');
    stageTab.open('rig', model);
    expect(stageTab.of(model)).toBe('rig');
    expect(stageTab.of(other)).toBe('model');
    stageTab.follow(model);
    expect(stageTab.of(model)).toBe('rig');
  });

  it('gives a job the tab of its task again once something else is selected', () => {
    stageTab.open('rig', model);
    stageTab.follow(rig);
    expect(stageTab.of(model)).toBe('model');
    expect(stageTab.of(rig)).toBe('rig');
  });

  it('goes back to the model tab when that tab is chosen', () => {
    stageTab.open('rig', model);
    stageTab.open('model', model);
    expect(stageTab.of(model)).toBe('model');
  });
  it('keeps the textile tab on the rig it was opened on', () => {
    stageTab.open('cloth', rig);
    expect(stageTab.of(rig)).toBe('cloth');
    stageTab.follow(model);
    expect(stageTab.of(rig)).toBe('rig');
  });
});
