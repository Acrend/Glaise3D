import type { CommercialUse, FilesState, ModelDescriptor, WorkerInfo } from '../api/types';

import {
  ANIMATION_TASK,
  ASSEMBLY_MERGE_TASK,
  IMAGE_PIECE_TASK,
  IMAGE_TASK,
  REVIEW_TASK,
  RIG_TASK,
  SHAPE_TASK
} from '../jobs/params';
import {
  SECONDARY_PARAMETERS,
  modelRole,
  taskChoiceFields,
  workerTasks,
  type RoleChoices,
  type TaskContext
} from './choices';

const workflows = [
  {
    id: 'default',
    title: 'workflowDefault',
    description: 'workflowDefaultDescription',
    tasks: [IMAGE_TASK, SHAPE_TASK]
  },
  {
    id: 'aligned',
    title: 'workflowAligned',
    description: 'workflowAlignedDescription',
    tasks: [IMAGE_TASK, SHAPE_TASK]
  },
  {
    id: 'open',
    title: 'workflowOpen',
    description: 'workflowOpenDescription',
    tasks: [IMAGE_TASK, SHAPE_TASK]
  },
  {
    id: 'light',
    title: 'workflowLight',
    description: 'workflowLightDescription',
    tasks: [IMAGE_TASK, SHAPE_TASK]
  },
  {
    id: 'pieces',
    title: 'workflowPieces',
    description: 'workflowPiecesDescription',
    tasks: [IMAGE_PIECE_TASK, SHAPE_TASK, ASSEMBLY_MERGE_TASK]
  },
  {
    id: 'rig',
    title: 'workflowRig',
    description: 'workflowRigDescription',
    tasks: [RIG_TASK, ANIMATION_TASK]
  },
  {
    id: 'review',
    title: 'workflowReview',
    description: 'workflowReviewDescription',
    tasks: [REVIEW_TASK]
  }
] as const;

type WorkflowId = (typeof workflows)[number]['id'];

export function modelFiles(worker: WorkerInfo, id: string) {
  return worker.status?.files?.find((files) => files.model === id);
}

export function modelEntry(worker: WorkerInfo, model: ModelDescriptor) {
  const files = modelFiles(worker, model.id);
  const job = worker.status?.job;
  const fetch = job?.kind === 'fetch' && job.model === model.id ? job : undefined;
  const state: FilesState | 'running' | 'unknown' =
    fetch?.state === 'running' ? 'running' : (files?.state ?? 'unknown');
  const hasFiles = files !== undefined || model.download_mb != null;
  return { worker, model, files, fetch, state, hasFiles };
}

export type ModelEntry = ReturnType<typeof modelEntry>;

/**
 * Mebibytes still to fetch before a model is complete, or undefined when it cannot be told.
 *
 * The files on disk count those the model shares with another one (a quantized variant reads
 * the encoder of its full model), so a variant whose base is installed is left with its own
 * file only. The declared size is an estimate: when the cache of an unfinished download is
 * already larger, nothing sensible can be said.
 */
export function leftToDownloadMb(
  model: Pick<ModelDescriptor, 'download_mb'>,
  files: { state: FilesState; disk_mb: number } | undefined
): number | undefined {
  if (files?.state === 'complete') return 0;
  if (model.download_mb == null) return undefined;
  const left = model.download_mb - (files?.disk_mb ?? 0);
  return left > 0 ? left : undefined;
}

export function catalogue(workers: readonly WorkerInfo[]) {
  return workers.flatMap((worker) =>
    (worker.manifest?.models ?? []).map((model) => ({
      ...modelEntry(worker, model),
      role: modelRole(worker, model)
    }))
  );
}

const severity: Record<CommercialUse, number> = { allowed: 0, conditional: 1, forbidden: 2 };

function licenceOf(models: readonly ModelEntry[]) {
  const level = models.reduce<CommercialUse>((worst, { model }) => {
    const use = model.licence.commercial_use;
    return severity[use] > severity[worst] ? use : worst;
  }, 'allowed');
  const causes =
    level === 'allowed'
      ? []
      : models
          .filter(({ model }) => model.licence.commercial_use === level)
          .map(({ model }) => model.title);
  return { level, causes };
}

function preferredModel(id: WorkflowId, context: TaskContext) {
  const { task, worker } = context;
  const field = taskChoiceFields(context).model;
  const models = (worker.manifest?.models ?? []).filter(({ id }) => field?.ids.includes(id));
  const fallback = models.find(({ id }) => id === field?.defaultId);

  if (id === 'aligned' && task.name === SHAPE_TASK) {
    return models.find(({ id }) => id === 'pixal3d');
  }
  // The INT8 versions of FLUX 3 Klein and TRELLIS.2 are the ones planned for 8 GB of VRAM and
  // 32 GB of RAM (ADR 0035).
  if (id === 'light' && (task.name === IMAGE_TASK || task.name === SHAPE_TASK)) {
    return models.find(({ variant }) => variant?.toLowerCase() === 'int8');
  }
  if (id === 'open') {
    const allowed = models.filter(({ licence }) => licence.commercial_use === 'allowed');
    return (
      allowed.find(({ id }) => id === fallback?.id) ??
      allowed.find(({ variant_of }) => !variant_of) ??
      allowed[0]
    );
  }
  if (id === 'review') return models.find(({ id }) => id === 'qwen3.8-27b') ?? fallback;
  return fallback;
}

function resolveChoices(id: WorkflowId, contexts: readonly TaskContext[]) {
  const selected: Record<string, string> = {};
  const models = new Map<string, ModelEntry>();
  const schemaOnly: string[] = [];
  for (const context of contexts) {
    const { task, worker } = context;
    const fields = taskChoiceFields(context);
    const field = fields.model;
    const model = preferredModel(id, context);
    if (
      !model &&
      ((id === 'aligned' && task.name === SHAPE_TASK) ||
        (id === 'light' && (task.name === IMAGE_TASK || task.name === SHAPE_TASK)) ||
        (id !== 'open' && (task.model || task.models?.length)))
    )
      return undefined;
    if (model && field) {
      selected[field.role] = model.id;
      models.set(model.id, modelEntry(worker, model));
    }

    for (const { name, preferredAllowed } of SECONDARY_PARAMETERS) {
      const option = fields[name];
      if (!option) continue;
      const descriptors = (worker.manifest?.models ?? []).filter(({ id }) =>
        option.ids.includes(id)
      );
      const allowed = descriptors.filter(({ licence }) => licence.commercial_use === 'allowed');
      const chosen =
        id === 'open' || id === 'light'
          ? ((allowed.find(({ id }) => id === preferredAllowed) ?? allowed[0])?.id ??
            (id === 'light' ? option.defaultId : undefined))
          : option.defaultId;
      if (chosen) {
        selected[name] = chosen;
        const descriptor = descriptors.find(({ id }) => id === chosen);
        if (descriptor) models.set(chosen, modelEntry(worker, descriptor));
        else if (!schemaOnly.includes(chosen)) schemaOnly.push(chosen);
      }
    }
  }

  return Object.keys(selected).length
    ? { selected: selected as RoleChoices, models: [...models.values()], schemaOnly }
    : undefined;
}

export function resolveWorkflows(workers: readonly WorkerInfo[]) {
  const contexts = workerTasks(workers);
  return workflows.flatMap((definition) => {
    const neededTasks = definition.tasks.flatMap(
      (name) => contexts.find(({ task }) => task.name === name) ?? []
    );
    if (neededTasks.length !== definition.tasks.length) return [];

    const resolved = resolveChoices(definition.id, neededTasks);
    if (!resolved) return [];
    const { selected, models, schemaOnly } = resolved;
    const needed = models.filter(({ state }) => state === 'missing' || state === 'partial');
    const remaining = needed.reduce<number | undefined>((total, { model, files }) => {
      const left = leftToDownloadMb(model, files);
      return total === undefined || left === undefined ? undefined : total + left;
    }, 0);

    return [
      {
        ...definition,
        selected,
        models,
        schemaOnly,
        needed,
        remaining,
        installed: models.filter(({ state }) => state === 'complete').length,
        licence: licenceOf(models)
      }
    ];
  });
}

export type Workflow = ReturnType<typeof resolveWorkflows>[number];
