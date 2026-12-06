import { SvelteSet } from 'svelte/reactivity';
import { api } from '../api/client';
import type { MemoryNeed, Step, SystemInfo, TaskInfo, WorkerInfo } from '../api/types';

import { modelOfTask } from '../jobs/inspect';
import { modelFiles } from '../models/workflows';
import { fits } from '../stage/memory';

type Panel = 'memory' | 'models';
type DownloadTarget = { worker: WorkerInfo; model: { id: string } };
let panel = $state<Panel | null>(null);
let workersRevision = 0;
let infoRequest = 0;

let info = $state<SystemInfo | null>(null);
let workers = $state<WorkerInfo[]>([]);
let tasks = $state<TaskInfo[]>([]);
let connected = $state(true);
const managingFiles = new SvelteSet<string>();

async function reserveFiles(worker: string, failure: string, operation: () => Promise<void>) {
  if (managingFiles.has(worker)) throw new Error(failure);
  managingFiles.add(worker);
  try {
    await operation();
  } finally {
    managingFiles.delete(worker);
  }
}

export const system = {
  get mode() {
    return info?.mode;
  },
  get version() {
    return info?.version;
  },
  get budget() {
    return info?.budget;
  },
  get hardware() {
    return info?.hardware;
  },
  get budgetOrigin() {
    return info?.budget_origin;
  },
  get panel() {
    return panel;
  },
  openPanel(next: Panel) {
    panel = next;
  },
  closePanel(current: Panel) {
    if (panel === current) panel = null;
  },
  get workers() {
    return workers;
  },
  /** False while the event stream is down. */
  get connected() {
    return connected;
  },
  setConnected(value: boolean) {
    connected = value;
  },

  schema(taskName: string) {
    return tasks.find((candidate) => candidate.task.name === taskName)?.task.params_schema;
  },

  /** True when a task exists and the worker that offers it can be reached. */
  offers(taskName: string): boolean {
    const task = tasks.find((candidate) => candidate.task.name === taskName);
    return !!task && workers.some((worker) => worker.name === task.worker && worker.reachable);
  },

  overBudget(taskName: string, then: readonly Step[] = []): boolean {
    return (
      fits(modelOfTask(taskName, workers), info?.budget) === 'none' ||
      then.some((step) => system.overBudget(step.task, step.then))
    );
  },

  setWorkers(next: WorkerInfo[]) {
    workersRevision++;
    workers = next;
  },

  async load(failure: string) {
    await Promise.all([system.refreshInfo(failure), system.refreshTasks(failure)]);
  },

  async refreshInfo(failure: string) {
    const revision = workersRevision;
    const request = ++infoRequest;
    const loaded = await api.system(failure);
    if (request !== infoRequest) return;
    info = loaded;
    if (revision === workersRevision) workers = loaded.workers;
  },

  /** A worker that appears or comes back can bring new tasks. */
  async refreshTasks(failure: string) {
    tasks = await api.tasks(failure);
  },

  async chooseBudget(budget: MemoryNeed | null, failure: string) {
    const updated = await api.chooseBudget(budget, failure);
    ++infoRequest;
    info = updated;
    await system.refreshInfo(failure);
  },

  async manageWorker(action: 'park' | 'unload', name: string, failure: string) {
    await api[action](name, failure);
    await system.refreshInfo(failure);
  },

  managingFiles(worker: string) {
    return managingFiles.has(worker);
  },

  async manageFiles(
    action: 'downloadModel' | 'deleteModel',
    worker: string,
    id: string,
    failure: string
  ) {
    await reserveFiles(worker, failure, async () => {
      await api[action](id, failure);
      await system.refreshInfo(failure);
    });
  },

  async downloadWorkflow(models: readonly DownloadTarget[], failure: string) {
    const groups = new Map<string, DownloadTarget[]>();
    for (const target of models) {
      const name = target.worker.name;
      const group = groups.get(name);
      if (group) group.push(target);
      else groups.set(name, [target]);
    }
    const results = await Promise.allSettled(
      [...groups].map(([name, group]) =>
        reserveFiles(name, failure, async () => {
          for (const [index, { model }] of group.entries()) {
            const worker = workers.find((entry) => entry.name === name);
            const files = worker && modelFiles(worker, model.id);
            if (files?.state === 'complete') continue;
            if (!worker?.reachable || worker.status?.busy || !files) throw new Error(failure);

            const started = await api.downloadModel(model.id, failure);
            await system.refreshInfo(failure);
            // The endpoint accepts a fetch immediately. Only this worker's next fetch must wait.
            if (index < group.length - 1) {
              const jobId = started.status?.job?.id;
              for (;;) {
                const current = workers.find((entry) => entry.name === name);
                if (!current?.reachable) throw new Error(failure);
                if (modelFiles(current, model.id)?.state === 'complete' && !current.status?.busy)
                  break;
                const job = current.status?.job;
                if (!job || job.id !== jobId || job.state !== 'running') {
                  throw new Error(job?.id === jobId ? (job?.error?.message ?? failure) : failure);
                }
                await new Promise((resolve) => setTimeout(resolve, 1000));
                await system.refreshInfo(failure);
              }
            }
          }
        })
      )
    );
    const rejected = results.find((result) => result.status === 'rejected');
    if (rejected) throw rejected.reason;
  }
};
