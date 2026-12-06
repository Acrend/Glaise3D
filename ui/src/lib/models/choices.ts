import type { ModelDescriptor, Step, TaskDescriptor, WorkerInfo } from '../api/types';
import { ANIMATION_TASK, IMAGE_TASK, REVIEW_TASK, RIG_TASK, SHAPE_TASK } from '../jobs/params';

export type RoleChoices = Readonly<Record<string, string>>;
export type TaskContext = { task: TaskDescriptor; worker: WorkerInfo };
type ChoiceField = { role: string; ids: readonly string[]; defaultId?: string };

export const SECONDARY_PARAMETERS = [
  { name: 'cutout', omitDefault: false, preferredAllowed: 'isnet' },
  { name: 'rasteriser', omitDefault: true, preferredAllowed: undefined }
] as const;
type SecondaryParameter = (typeof SECONDARY_PARAMETERS)[number]['name'];
export type ChoiceParameter = 'model' | SecondaryParameter;

const primaryTasks = [IMAGE_TASK, SHAPE_TASK, REVIEW_TASK, RIG_TASK, ANIMATION_TASK];

function taskKind(name: string) {
  return name.endsWith('.review') ? 'judge' : name.split('.')[0];
}

/** An omitted list means that the task only runs with its default. */
export function taskModelIds(task: TaskDescriptor) {
  return [...new Set([...(task.model ? [task.model] : []), ...(task.models ?? [])])];
}

function secondaryChoiceField(
  task: TaskDescriptor,
  name: SecondaryParameter
): ChoiceField | undefined {
  const schema = task.params_schema as {
    properties?: Partial<Record<SecondaryParameter, { enum?: unknown; default?: unknown }>>;
  };
  const field = schema.properties?.[name];
  const ids = Array.isArray(field?.enum)
    ? [...new Set(field.enum.filter((id): id is string => typeof id === 'string'))]
    : [];
  if (!ids.length) return undefined;
  const defaultId =
    typeof field?.default === 'string' && ids.includes(field.default) ? field.default : undefined;
  return { role: name, ids, defaultId };
}

export function modelRole(worker: WorkerInfo, model: ModelDescriptor): string {
  if (model.role != null) return model.role;
  const task = worker.manifest?.tasks.find((task) => taskModelIds(task).includes(model.id));
  const primary = task && taskKind(task.name);
  if (primary) return primary;
  const secondary = SECONDARY_PARAMETERS.find(({ name }) =>
    worker.manifest?.tasks.some((task) => secondaryChoiceField(task, name)?.ids.includes(model.id))
  );
  return secondary?.name ?? worker.manifest?.name ?? worker.name;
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

  const fields: Partial<Record<ChoiceParameter, ChoiceField>> = { model };
  for (const { name } of SECONDARY_PARAMETERS) fields[name] = secondaryChoiceField(task, name);
  return fields;
}

export function selectableChoiceField(context: TaskContext | undefined, param: ChoiceParameter) {
  const field = context && taskChoiceFields(context)[param];
  return field && field.ids.length > 1 ? field : undefined;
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
  const params: Partial<Record<ChoiceParameter, string>> = {};
  const model = fields.model && context.task.models?.length && selectedId(fields.model, choices);
  if (model) params.model = model;
  for (const { name, omitDefault } of SECONDARY_PARAMETERS) {
    const field = fields[name];
    if (!field) continue;
    const id = selectedId(field, choices);
    if (id && (!omitDefault || id !== field.defaultId)) params[name] = id;
  }
  return params;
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
