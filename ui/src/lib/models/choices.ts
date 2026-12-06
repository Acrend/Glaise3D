import type { ModelDescriptor, Step, TaskDescriptor, WorkerInfo } from '../api/types';
import { ANIMATION_TASK, IMAGE_TASK, REVIEW_TASK, RIG_TASK, SHAPE_TASK } from '../jobs/params';

export type RoleChoices = Readonly<Record<string, string>>;
export type TaskContext = { task: TaskDescriptor; worker: WorkerInfo };
type ChoiceField = { role: string; ids: readonly string[]; defaultId?: string };

const primaryTasks = [IMAGE_TASK, SHAPE_TASK, REVIEW_TASK, RIG_TASK, ANIMATION_TASK];

function taskKind(name: string) {
  return name.endsWith('.review') ? 'judge' : name.split('.')[0];
}

/** An omitted list means that the task only runs with its default. */
export function taskModelIds(task: TaskDescriptor) {
  return [...new Set([...(task.model ? [task.model] : []), ...(task.models ?? [])])];
}

function cutoutSchema(task: TaskDescriptor) {
  const schema = task.params_schema as {
    properties?: { cutout?: { enum?: unknown; default?: unknown } };
  };
  const field = schema.properties?.cutout;
  const ids = Array.isArray(field?.enum)
    ? [...new Set(field.enum.filter((id): id is string => typeof id === 'string'))]
    : [];
  return { field, ids };
}

export function modelRole(worker: WorkerInfo, model: ModelDescriptor): string {
  const task = worker.manifest?.tasks.find((task) => taskModelIds(task).includes(model.id));
  const cutout = worker.manifest?.tasks.some((task) => cutoutSchema(task).ids.includes(model.id));
  return (
    model.role ??
    (task ? taskKind(task.name) : cutout ? 'cutout' : worker.manifest?.name) ??
    worker.name
  );
}

export function workerTasks(workers: readonly WorkerInfo[]): TaskContext[] {
  return workers.flatMap((worker) =>
    (worker.manifest?.tasks ?? []).map((task) => ({ task, worker }))
  );
}

/**
 * The choice of model that the chip of a worker offers in the header: the one of its main task
 * (the first of `primaryTasks` that it runs, else its first task). Undefined when the worker has
 * no task with a model.
 */
export function workerModelChoice(worker: WorkerInfo) {
  const contexts = workerTasks([worker]);
  const main =
    primaryTasks
      .map((name) => contexts.find(({ task }) => task.name === name))
      .find((context) => context !== undefined) ?? contexts[0];
  const field = main && taskChoiceFields(main).model;
  return main && field ? { ...main, field } : undefined;
}

export function taskChoiceFields({ task, worker }: TaskContext) {
  const models = (worker.manifest?.models ?? []).filter(({ id }) =>
    taskModelIds(task).includes(id)
  );
  const primary = models.find(({ id }) => id === task.model) ?? models[0];
  const model: ChoiceField | undefined = primary && {
    role: modelRole(worker, primary),
    ids: models.map(({ id }) => id),
    defaultId: models.find(({ id }) => id === task.model)?.id
  };

  const { field, ids } = cutoutSchema(task);
  const cutout: ChoiceField | undefined = ids.length
    ? {
        role: 'cutout',
        ids,
        defaultId:
          typeof field?.default === 'string' && ids.includes(field.default)
            ? field.default
            : undefined
      }
    : undefined;

  return { model, cutout };
}

export function selectedId(field: ChoiceField, choices: RoleChoices) {
  const id = Object.hasOwn(choices, field.role) ? choices[field.role] : undefined;
  return id && field.ids.includes(id) ? id : field.defaultId;
}

export function roleOptions(contexts: readonly TaskContext[]) {
  const options = new Map<string, Set<string>>();
  for (const context of contexts) {
    for (const field of Object.values(taskChoiceFields(context))) {
      if (!field) continue;
      const ids = options.get(field.role) ?? new Set<string>();
      for (const id of field.ids) ids.add(id);
      options.set(field.role, ids);
    }
  }
  return options;
}

/** The catalogue uses the main task's default for a role shared by several tasks. */
export function roleDefaults(contexts: readonly TaskContext[]): RoleChoices {
  const defaults = new Map<string, string>();
  const ordered = [
    ...primaryTasks.flatMap((name) => contexts.filter(({ task }) => task.name === name)),
    ...contexts
  ];
  for (const context of ordered) {
    for (const field of Object.values(taskChoiceFields(context))) {
      if (field?.defaultId && !defaults.has(field.role)) defaults.set(field.role, field.defaultId);
    }
  }
  return Object.fromEntries(defaults);
}

/** Fixed-model tasks already use their default. Leave their wire parameters as declared. */
export function choiceParams(context: TaskContext | undefined, choices: RoleChoices) {
  if (!context) return {};
  const fields = taskChoiceFields(context);
  const model = fields.model && context.task.models?.length && selectedId(fields.model, choices);
  const cutout = fields.cutout && selectedId(fields.cutout, choices);
  return { ...(model ? { model } : {}), ...(cutout ? { cutout } : {}) };
}

export function withStepChoices(
  steps: readonly Step[],
  paramsFor: (task: string) => Record<string, unknown>
): Step[] {
  return steps.map((step) => ({
    ...step,
    params: { ...paramsFor(step.task), ...step.params },
    ...(step.then && { then: withStepChoices(step.then, paramsFor) })
  }));
}
