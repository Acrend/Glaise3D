import type { FullConfig } from '@playwright/test';
import type { SystemInfo } from '../../ui/src/lib/api/types';

// Runs once before the tests: waits until the application answers and its workers have announced
// their tasks, so that no test fails for having started a second too early.
export default function waitForApp(config: FullConfig) {
  return appIsReady(config.projects[0].use.baseURL as string);
}

/**
 * Waits for the application at this address. Returns what to call once the tests are over, when
 * a budget had to be set for them.
 */
export async function appIsReady(baseURL: string) {
  const deadline = Date.now() + 60_000;
  let last = 'no answer yet';

  while (Date.now() < deadline) {
    try {
      const response = await fetch(new URL('/api/v1/tasks', baseURL));
      const body = (await response.json()) as { tasks: unknown[] };
      if (response.ok && body.tasks.length >= 2) {
        const systemUrl = new URL('/api/v1/system', baseURL);
        const info = (await (await fetch(systemUrl)).json()) as SystemInfo;
        if (info.workers.length && info.workers.every((worker) => worker.reachable)) {
          // Simulated jobs do not allocate the memory they advertise. On small CI machines
          // choose a test budget large enough to exercise the job flows.
          if (
            info.mode === 'demo' &&
            info.budget_origin === 'detected' &&
            (info.budget?.ram_mb ?? 0) < 64_000
          ) {
            const budgetUrl = new URL('/api/v1/system/budget', baseURL);
            const setBudget = async (budget: SystemInfo['budget']) => {
              const saved = await fetch(budgetUrl, {
                method: 'PUT',
                headers: { 'content-type': 'application/json' },
                body: JSON.stringify({ budget }),
              });
              if (!saved.ok)
                throw new Error(`Could not set the simulated budget: HTTP ${saved.status}`);
            };
            await setBudget({ vram_mb: 16_000, ram_mb: 64_000 });
            return () => setBudget(null);
          }
          return;
        }
      }
      last = `HTTP ${response.status}, ${body.tasks?.length ?? 0} task(s)`;
    } catch (error) {
      last = String(error);
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(
    `The application at ${baseURL} is not ready (${last}). ` +
      'Under `task test:app`, read `docker compose --project-name glaise3d-test logs`; ' +
      'run by hand, start the application first (`task up`).',
  );
}
