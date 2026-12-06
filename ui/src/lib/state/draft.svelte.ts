// The form of the Create panel, kept outside the panel so that another part of the screen can
// fill it: "use these settings" on a finished image puts its prompt, framing, format and seed back there.
import {
  DEFINITIONS,
  FORMATS,
  FRAMINGS,
  framingSettingsOf,
  type FramingSettings
} from '../jobs/framing';
import type { Job } from '../api/types';
import { modelUsedBy } from '../jobs/inspect';
import { taskChoiceFields } from '../models/choices';
import { choices } from './choices.svelte';
import { system } from './system.svelte';
import { draftOf, EMPTY_DRAFT, IMAGE_TASK, type ImageDraft } from '../jobs/params';

let framing = $state<FramingSettings>(framingSettingsOf());
let draft = $state<Pick<ImageDraft, 'prompt' | 'seedText'>>({
  prompt: EMPTY_DRAFT.prompt,
  seedText: EMPTY_DRAFT.seedText
});

export const imageDraft = {
  get prompt() {
    return draft.prompt;
  },
  set prompt(value: string) {
    draft.prompt = value;
  },
  get framing() {
    return framing;
  },
  set framing(value: FramingSettings) {
    framing = value;
  },
  restore() {
    try {
      const saved = JSON.parse(localStorage.getItem('glaise3d.framing') ?? 'null');
      if (!saved) return;
      framing = {
        framing: FRAMINGS.find((item) => item === saved.framing) ?? 'auto',
        format: FORMATS.find((item) => item === saved.format) ?? 'auto',
        definition: DEFINITIONS.find((item) => item === saved.definition) ?? 'standard'
      };
    } catch {
      // The form still holds its choices for this session.
    }
  },
  save() {
    try {
      localStorage.setItem('glaise3d.framing', JSON.stringify(framing));
    } catch {
      // The form still holds its choices for this session.
    }
  },
  get seedText() {
    return draft.seedText;
  },
  set seedText(value: string) {
    draft.seedText = value;
  },

  /** Replaces the whole form. */
  fill(job: Job) {
    const next = draftOf(job.params, job.result?.metadata);
    framing = framingSettingsOf(job.params);
    const context = system.taskContext(IMAGE_TASK);
    const model = modelUsedBy(job, system.workers);
    const field = context && taskChoiceFields(context).model;
    const id = model && field?.ids.includes(model.id) ? model.id : field?.defaultId;
    if (field && id) choices.set({ [field.role]: id });
    draft = { prompt: next.prompt, seedText: next.seedText };
  }
};
