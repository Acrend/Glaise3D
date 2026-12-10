// What the licence of each model says, read in its text (ADR 0004: third-party licences are data).
// A worker reports a model's licence name and its level; what the text asks of the user is written
// here, because every sentence the interface shows lives in the catalogues, in English and in
// French. A model that is not listed shows its name, its level and a link to its licence.
//
// The texts were read on the dates below: the FLUX Kommunity License v1.0, the Qwen Research
// License (release of 2026-09-20), the DINOv3 License (repository text of 2025-08-19, and Meta's
// page of 2025-08-14, which adds "Built with DINOv3") and CC BY-NC 4.0 on 2026-12-07; the others
// by the prototype between 2026-11-30 and 2026-12-04. Article numbers are those of each text.
import type { MessageKey } from '../i18n';

export interface LicenceTerms {
  /** What the text allows for what the model makes: threshold, fee, ownership. */
  rule: MessageKey;
  /** What the user must do or avoid, concretely. */
  duties: MessageKey[];
  /** Whether the model itself may be passed on, and how; absent when the text was not read for it. */
  sharing?: MessageKey;
  /** The way out of the restriction the licence itself offers, when it is one. */
  lift?: MessageKey;
  /** The day the text was read, as an ISO date; absent when it was not read here. */
  read?: string;
}

const FREE: LicenceTerms = {
  rule: 'termsFreeRule',
  duties: [],
  sharing: 'termsFreeSharing',
  read: '2026-11-30'
};

const FLUX_KOMMUNITY: LicenceTerms = {
  rule: 'termsFluxRule',
  duties: [
    'termsFluxAbove',
    'termsFluxFilter',
    'termsFluxDisclose',
    'termsFluxNoTraining',
    'termsFluxUses'
  ],
  sharing: 'termsFluxSharing',
  lift: 'termsFluxLift',
  read: '2026-12-07'
};

const QWEN_RESEARCH: LicenceTerms = {
  rule: 'termsQwenRule',
  duties: ['termsQwenNoSale', 'termsQwenBuiltWith'],
  sharing: 'termsQwenSharing',
  lift: 'termsQwenLift',
  read: '2026-12-07'
};

const WITH_DINOV3: LicenceTerms = {
  rule: 'termsDinoRule',
  duties: ['termsDinoUses'],
  sharing: 'termsDinoSharing',
  read: '2026-12-07'
};

/** Keyed by the identifier of the model, as the workers (real and simulated) report it. */
export const LICENCE_TERMS: Readonly<Record<string, LicenceTerms>> = {
  'flux-2-klein-4b': { ...FREE, read: '2026-12-02' },
  'flux-2-klein-4b-nf4': { ...FREE, read: '2026-12-02' },
  // Its encoder comes from unsloth/FLUX.2-klein-4B-FP8, under Apache-2.0 as the original.
  'flux-2-klein-4b-q8_0-fp8': { ...FREE, read: '2026-12-10' },
  'flux-3-klein': FLUX_KOMMUNITY,
  // The ComfyUI repository's files, under the same licence (its upsampler alone is Apache-2.0).
  'flux-3-klein-int8-pup': FLUX_KOMMUNITY,
  'qwen-image-2.1-turbo': QWEN_RESEARCH,
  'trellis-2-4b': WITH_DINOV3,
  pixal3d: { ...WITH_DINOV3, duties: [...WITH_DINOV3.duties, 'termsPixalEu'] },
  birefnet: { ...FREE, read: '2026-12-02' },
  'rmbg-2.0': {
    rule: 'termsRmbgRule',
    duties: ['termsRmbgNoSale'],
    sharing: 'termsNcSharing',
    lift: 'termsRmbgLift',
    read: '2026-12-07'
  },
  // The rasterisers of a shape export: this repository's own (Apache-2.0), or NVIDIA's.
  glaise: { rule: 'termsFreeRule', duties: [], sharing: 'termsFreeSharing' },
  nvdiffrast: {
    rule: 'termsNvdiffrastRule',
    duties: ['termsNvdiffrastNoSale'],
    lift: 'termsNvdiffrastLift',
    read: '2026-11-30'
  },
  skintokens: FREE,
  unirig: FREE,
  unimate: {
    rule: 'termsUnimateRule',
    duties: ['termsUnimateNoSale', 'termsUnimateCredit'],
    sharing: 'termsUnimateSharing',
    lift: 'termsUnimateLift',
    read: '2026-12-07'
  },
  ultratex: {
    rule: 'termsUltratexRule',
    duties: ['termsUltratexNoSale'],
    lift: 'termsUltratexLift',
    read: '2026-12-07'
  },
  // The judges were not read: what matters is that they write nothing into the files.
  'qwen3.5-9b': { rule: 'termsJudgeRule', duties: [], sharing: 'termsFreeSharing' },
  'qwen3.8-27b': { rule: 'termsJudgeRule', duties: [], sharing: 'termsFreeSharing' },
  'gemma-4-12b': { rule: 'termsJudgeRule', duties: [], sharing: 'termsFreeSharing' }
};

/** The terms of a model, if its licence was read. */
export function termsOf(modelId: string): LicenceTerms | undefined {
  return LICENCE_TERMS[modelId];
}

/** Every duty of `models`, once each, in the order they come: what the result asks of the user. */
export function dutiesOf(modelIds: readonly string[]): MessageKey[] {
  const duties = new Set<MessageKey>();
  for (const id of modelIds) for (const duty of termsOf(id)?.duties ?? []) duties.add(duty);
  return [...duties];
}
