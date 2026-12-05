import { api } from '../api/client';
import type { SystemInfo, TaskInfo, WorkerInfo } from '../api/types';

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

  /** True when a task exists and the worker that offers it can be reached. */
  offers(taskName: string): boolean {
    const task = tasks.find((candidate) => candidate.task.name === taskName);
    return !!task && workers.some((worker) => worker.name === task.worker && worker.reachable);
  },

  setWorkers(next: WorkerInfo[]) {
    workers = next;
  },

  async load(failure: string) {
    const [loaded, loadedTasks] = await Promise.all([api.system(failure), api.tasks(failure)]);
    info = loaded;
    workers = loaded.workers;
    tasks = loadedTasks;
  },

  /** A worker that appears or comes back can bring new tasks. */
  async refreshTasks(failure: string) {
    tasks = await api.tasks(failure);
  }
};
