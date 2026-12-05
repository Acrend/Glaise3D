// The form of the Create panel, kept outside the panel so that another part of the screen can
// fill it: "use these settings" on a finished image puts its prompt, size and seed back there.
import { EMPTY_DRAFT, type ImageDraft, type ImageSize } from '../jobs/params';

let draft = $state<ImageDraft>({ ...EMPTY_DRAFT });

export const imageDraft = {
  get prompt() {
    return draft.prompt;
  },
  set prompt(value: string) {
    draft.prompt = value;
  },
  get size() {
    return draft.size;
  },
  set size(value: ImageSize) {
    draft.size = value;
  },
  get seedText() {
    return draft.seedText;
  },
  set seedText(value: string) {
    draft.seedText = value;
  },

  /** Replaces the whole form. */
  fill(next: ImageDraft) {
    draft = { ...next };
  }
};
