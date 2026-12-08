import { customClipsOf, type CustomClip } from '../jobs/chain';
import { modelOptionsOf, type ModelOptions } from '../jobs/model-settings';
import {
  ANIMATION_TRIES,
  PRESETS,
  RESOLUTIONS,
  RIG_TRIES,
  type Preset,
  type Resolution
} from '../jobs/params';

const STORAGE_KEY = 'glaise3d.chain';

interface ChainSettings {
  model: boolean;
  options: ModelOptions;
  rig: boolean;
  clips: boolean;
  custom: boolean;
  customClips: CustomClip[];
  resolution: Resolution;
  preset: Preset;
  rigTries: number;
  clipTries: number;
}

export function readChainSettings(): ChainSettings {
  let saved: Partial<ChainSettings> | undefined;
  try {
    saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null') ?? undefined;
  } catch {
    // Invalid settings and blocked storage both use the same defaults.
  }
  return {
    model: saved?.model === true,
    options: modelOptionsOf(saved?.options),
    rig: saved?.rig === true,
    clips: saved?.clips === true,
    custom: saved?.custom === true,
    customClips: customClipsOf(saved?.customClips),
    resolution: RESOLUTIONS.find((option) => option === saved?.resolution) ?? 1024,
    preset: PRESETS.find((option) => option === saved?.preset) ?? 'all_round',
    rigTries: RIG_TRIES.find((option) => option === saved?.rigTries) ?? 1,
    clipTries: ANIMATION_TRIES.find((option) => option === saved?.clipTries) ?? 1
  };
}

export function saveChainSettings(settings: ChainSettings): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch {
    // The form still holds its choices for this session.
  }
}
