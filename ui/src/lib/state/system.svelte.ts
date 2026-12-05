import { api } from '../api/client';
import type { MemoryNeed, Step, SystemInfo, TaskInfo, WorkerInfo } from '../api/types';

import { modelOfTask } from '../jobs/inspect';
import { fits } from '../stage/memory';

type Panel = 'memory' | 'models';
let panel = $state<Panel | null>(null);
let workersRevision = 0;
let infoRequest = 0;

let info = $state<SystemInfo | null>(null);
let workers = $state<WorkerInfo[]>([]);
let tasks = $state<TaskInfo[]>([]);
let connected = $state(true);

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

  async manageFiles(action: 'downloadModel' | 'deleteModel', id: string, failure: string) {
    await api[action](id, failure);
    await system.refreshInfo(failure);
  }
};
