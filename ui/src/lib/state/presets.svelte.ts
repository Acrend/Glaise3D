// The presets the user saved, kept in the browser: one list for prompts, one for 3D model settings.
import {
  addPreset,
  parseModelPreset,
  parsePresets,
  parsePromptPreset,
  removePreset,
  renamePreset,
  type ModelPresetValue,
  type OwnPreset
} from '../jobs/presets';

function createStore<T>(key: string, parseValue: (value: unknown) => T | undefined) {
  let list = $state<OwnPreset<T>[]>([]);

  function keep(next: OwnPreset<T>[]) {
    list = next;
    try {
      localStorage.setItem(key, JSON.stringify(next));
    } catch {
      // The presets still work until the page is closed.
    }
  }

  return {
    get list() {
      return list;
    },
    restore() {
      try {
        list = parsePresets(JSON.parse(localStorage.getItem(key) ?? '[]'), parseValue);
      } catch {
        // Unreadable storage: start with no preset of his own.
      }
    },
    /** Returns the id of the new preset, or undefined when the name was empty. */
    save(name: string, value: T) {
      const id = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
      const next = addPreset(list, name, value, id);
      if (next.length === list.length) return undefined;
      keep(next);
      return id;
    },
    rename(id: string, name: string) {
      keep(renamePreset(list, id, name));
    },
    remove(id: string) {
      keep(removePreset(list, id));
    }
  };
}

export const promptPresets = createStore<string>('glaise3d.prompt-presets', parsePromptPreset);
export const modelPresets = createStore<ModelPresetValue>(
  'glaise3d.model-presets',
  parseModelPreset
);
