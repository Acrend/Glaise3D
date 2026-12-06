import {
  choiceParams,
  roleDefaults,
  roleOptions,
  selectedId,
  taskChoiceFields,
  workerTasks,
  type ChoiceParameter,
  type RoleChoices,
  type TaskContext
} from '../models/choices';
import type { WorkerInfo } from '../api/types';

const storageKey = 'glaise3d.model-choices';
let saved = $state<RoleChoices>({});

export const choices = {
  restore() {
    try {
      const value: unknown = JSON.parse(localStorage.getItem(storageKey) ?? '{}');
      if (value && typeof value === 'object' && !Array.isArray(value)) {
        saved = Object.fromEntries(
          Object.entries(value).filter(([, id]) => typeof id === 'string')
        );
      }
    } catch {
      // The session can still use its default choices.
    }
  },

  set(next: RoleChoices) {
    saved = { ...saved, ...next };
    try {
      localStorage.setItem(storageKey, JSON.stringify(saved));
    } catch {
      // Keep using the choices for this session.
    }
  },

  resolved(workers: readonly WorkerInfo[]): RoleChoices {
    const contexts = workerTasks(workers);
    const defaults = roleDefaults(contexts);
    const result = new Map<string, string>();
    for (const [role, ids] of roleOptions(contexts)) {
      const id = selectedId({ role, ids: [...ids], defaultId: defaults[role] }, saved);
      if (id) result.set(role, id);
    }
    return Object.fromEntries(result);
  },

  forTask(context: TaskContext, param: ChoiceParameter) {
    const field = taskChoiceFields(context)[param];
    return field && selectedId(field, saved);
  },

  params(context: TaskContext | undefined) {
    return choiceParams(context, saved);
  }
};
