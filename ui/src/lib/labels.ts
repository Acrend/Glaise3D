// Words for the states and tasks of jobs. Kept apart from the components because the history,
// the stage and the identity card all need them.
import type { Job, JobState } from './api/types';
import { jobPrompt, sourceJobOf } from './jobs/inspect';
import type { MessageKey } from './i18n';
import { t } from './state/language.svelte';

const STATE_KEYS = {
  queued: 'stateQueued',
  running: 'stateRunning',
  succeeded: 'stateSucceeded',
  failed: 'stateFailed',
  cancelled: 'stateCancelled',
  interrupted: 'stateInterrupted'
} as const satisfies Record<JobState, MessageKey>;

const TASK_KEYS: Record<string, MessageKey> = {
  'image.generate': 'taskImageGenerate',
  'shape.generate': 'taskShapeGenerate'
};

export const stateLabel = (state: JobState) => t(STATE_KEYS[state]);

/** A task we have no word for is shown by its name, which is readable enough (`audio.generate`). */
export function taskLabel(task: string): string {
  const key = TASK_KEYS[task];
  return key ? t(key) : task;
}

/** One line that tells jobs of the same task apart: the prompt, or for a 3D model the prompt of its image. */
export function jobSummary(job: Job, jobs: readonly Job[]): string {
  const own = jobPrompt(job);
  if (own) return own;
  const source = sourceJobOf(job, jobs);
  if (source) {
    const prompt = jobPrompt(source);
    return prompt ? t('historyFromImage', { prompt }) : t('historyFromImagePlain');
  }
  return job.task === 'shape.generate' ? t('historyFromImagePlain') : t('historyNoPrompt');
}
