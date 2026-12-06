import type { CommercialUse, FilesState, ModelDescriptor, WorkerInfo } from '../api/types';

const workflows = [
  {
    id: 'default',
    title: 'workflowDefault',
    description: 'workflowDefaultDescription',
    kinds: ['image', 'shape']
  },
  {
    id: 'pieces',
    title: 'workflowPieces',
    description: 'workflowPiecesDescription',
    kinds: ['image', 'shape', 'assembly']
  },
  {
    id: 'rig',
    title: 'workflowRig',
    description: 'workflowRigDescription',
    kinds: ['rig', 'animation']
  },
  {
    id: 'review',
    title: 'workflowReview',
    description: 'workflowReviewDescription',
    kinds: ['judge']
  }
] as const;

export function modelFiles(worker: WorkerInfo, id: string) {
  return worker.status?.files?.find((files) => files.model === id);
}

export function modelEntry(worker: WorkerInfo, model: ModelDescriptor) {
  const files = modelFiles(worker, model.id);
  const job = worker.status?.job;
  const fetch = job?.kind === 'fetch' && job.model === model.id ? job : undefined;
  const state: FilesState | 'running' | 'unknown' =
    fetch?.state === 'running' ? 'running' : (files?.state ?? 'unknown');
  return { worker, model, files, fetch, state };
}

type ModelEntry = ReturnType<typeof modelEntry>;

function taskKind(name: string) {
  return name.endsWith('.review') ? 'judge' : name.split('.')[0];
}

function workerKinds(worker: WorkerInfo) {
  const manifest = worker.manifest;
  return manifest
    ? new Set([manifest.name, ...manifest.tasks.map((task) => taskKind(task.name))])
    : new Set<string>();
}

export function catalogue(workers: readonly WorkerInfo[]) {
  return workers.flatMap((worker) =>
    (worker.manifest?.models ?? []).map((model) => {
      const tasks = worker.manifest?.tasks.filter((task) => task.model === model.id) ?? [];
      const kind = tasks[0] ? taskKind(tasks[0].name) : worker.manifest?.name;
      return { ...modelEntry(worker, model), kind };
    })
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

export function resolveWorkflows(workers: readonly WorkerInfo[]) {
  const byKind = workers.map((worker) => ({ worker, kinds: workerKinds(worker) }));
  return workflows.flatMap((definition) => {
    const groups = definition.kinds.map((kind) =>
      byKind.filter((entry) => entry.kinds.has(kind)).map(({ worker }) => worker)
    );
    if (groups.some((group) => group.length === 0)) return [];

    // Tasks may share a model. Auxiliary models are declared alongside the task models.
    const models = [
      ...new Map(
        catalogue([...new Set(groups.flat())]).map((entry) => [entry.model.id, entry])
      ).values()
    ];
    const needed = models.filter(({ state }) => state === 'missing' || state === 'partial');
    const remaining = needed.reduce<number | undefined>((total, { model, files }) => {
      if (total === undefined || model.download_mb == null) return undefined;
      const left = model.download_mb - (files?.disk_mb ?? 0);
      // The declared estimate can be smaller than the cache of an unfinished download.
      return left > 0 ? total + left : undefined;
    }, 0);

    return [
      {
        ...definition,
        models,
        needed,
        remaining,
        installed: models.filter(({ state }) => state === 'complete').length,
        licence: licenceOf(models)
      }
    ];
  });
}

export type Workflow = ReturnType<typeof resolveWorkflows>[number];
