import type { FullConfig } from '@playwright/test';

// Runs once before the tests: waits until the application answers and its workers have announced
// their tasks, so that no test fails for having started a second too early.
export default async function waitForApp(config: FullConfig): Promise<void> {
  const baseURL = config.projects[0].use.baseURL as string;
  const deadline = Date.now() + 60_000;
  let last = 'no answer yet';

  while (Date.now() < deadline) {
    try {
      const response = await fetch(new URL('/api/v1/tasks', baseURL));
      const body = (await response.json()) as { tasks: unknown[] };
      if (response.ok && body.tasks.length >= 2) return;
      last = `HTTP ${response.status}, ${body.tasks?.length ?? 0} task(s)`;
    } catch (error) {
      last = String(error);
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(`The application at ${baseURL} is not ready (${last}). Start it with: task up`);
}
