import type { Engines, Job, StreamEvent, WorkerInfo } from './types';

const EVENTS_URL = '/api/v1/events';
/** Delay before opening the stream again when the browser gave up on it. */
const REOPEN_DELAY_MS = 3000;

/** Parses the data of one server-sent event; returns null for anything that is not an `Event`. */
export function parseStreamEvent(data: string): StreamEvent | null {
  try {
    const value: unknown = JSON.parse(data);
    if (typeof value !== 'object' || value === null || !('type' in value)) return null;
    if (value.type === 'job' && 'job' in value) return value as StreamEvent;
    if (value.type === 'workers' && 'workers' in value) return value as StreamEvent;
    if (value.type === 'deleted' && 'jobs' in value) return value as StreamEvent;
    if (value.type === 'engines' && 'engines' in value) return value as StreamEvent;
    return null;
  } catch {
    return null;
  }
}

export interface EventHandlers {
  /** Called on every (re)connection: events missed while away are not replayed, so refetch. */
  onOpen: () => void;
  onLost: () => void;
  onJob: (job: Job) => void;
  onWorkers: (workers: WorkerInfo[]) => void;
  /** Jobs were deleted, here or from another window. */
  onDeleted: (jobs: string[]) => void;
  /** An engine was installed or deleted, or its installation moved on. */
  onEngines: (engines: Engines) => void;
}

/** Opens the event stream and keeps it open. Returns a function that closes it. */
export function openEventStream(handlers: EventHandlers): () => void {
  let source: EventSource | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopped = false;

  const listen = (name: 'job' | 'workers' | 'deleted' | 'engines') =>
    source?.addEventListener(name, (message) => {
      const event = parseStreamEvent((message as MessageEvent<string>).data);
      if (event?.type === 'job') handlers.onJob(event.job);
      if (event?.type === 'workers') handlers.onWorkers(event.workers);
      if (event?.type === 'deleted') handlers.onDeleted(event.jobs);
      if (event?.type === 'engines') handlers.onEngines(event.engines);
    });

  const connect = () => {
    const current = new EventSource(EVENTS_URL);
    source = current;
    current.addEventListener('open', () => handlers.onOpen());
    current.addEventListener('error', () => {
      handlers.onLost();
      // While the browser is still retrying by itself there is nothing to do. It gives up
      // (CLOSED) on a bad response, and then we try again ourselves.
      if (current.readyState === EventSource.CLOSED && !stopped) {
        timer = setTimeout(connect, REOPEN_DELAY_MS);
      }
    });
    listen('job');
    listen('workers');
    listen('deleted');
    listen('engines');
  };

  connect();
  return () => {
    stopped = true;
    clearTimeout(timer);
    source?.close();
  };
}
