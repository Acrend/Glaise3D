// Words for the states and tasks of jobs. Kept apart from the components because the history,
// the stage and the identity card all need them.
import type { Job, JobState } from './api/types';
import { jobFileName, jobPrompt, sourceJobOf } from './jobs/inspect';
import { EXPORT_TASK, IMPORT_TASK, SHAPE_TASK, type Preset } from './jobs/params';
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
  'image.import': 'taskImageImport',
  'shape.generate': 'taskShapeGenerate',
  'shape.export': 'taskShapeExport'
};

/** The export presets: the long text of the forms, and the short name used inside a sentence. */
export const PRESET_LABELS: Record<Preset, MessageKey> = {
  all_round: 'presetAllRound',
  game: 'presetGame'
};
const PRESET_NAMES: Record<Preset, MessageKey> = {
  all_round: 'presetNameAllRound',
  game: 'presetNameGame'
};

export const stateLabel = (state: JobState) => t(STATE_KEYS[state]);

/** A task we have no word for is shown by its name, which is readable enough (`audio.generate`). */
export function taskLabel(task: string): string {
  const key = TASK_KEYS[task];
  return key ? t(key) : task;
}

/**
 * One line that tells jobs of the same task apart: the prompt, the name of an imported file, or
 * for a 3D model the prompt (or file name) of its image.
 */
export function jobSummary(job: Job, jobs: readonly Job[]): string {
  if (job.task === EXPORT_TASK) {
    const { preset } = job.params as { preset?: unknown };
    return preset === 'all_round' || preset === 'game'
      ? t('historyExported', { preset: t(PRESET_NAMES[preset]) })
      : t('historyExportedPlain');
  }
  const own = jobPrompt(job);
  if (own) return own;
  if (job.task === IMPORT_TASK) return jobFileName(job) ?? t('historyNoFileName');
  const source = sourceJobOf(job, jobs);
  if (source) {
    const prompt = jobPrompt(source);
    if (prompt) return t('historyFromImage', { prompt });
    const name = jobFileName(source);
    if (name) return t('historyFromPicture', { name });
    return t('historyFromImagePlain');
  }
  return job.task === SHAPE_TASK ? t('historyFromImagePlain') : t('historyNoPrompt');
}
