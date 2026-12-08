// The painter a 3D repaint runs with: the repaint model chosen in the interface, or the task's
// own. Its files are downloaded from the Models window only (UltraTex asks for its licence to be
// accepted first), so a form that would chain a repaint without them sends the person there
// instead of asking for a job that would fail.
import { REPAINT_TASK, repaintsMaterials } from '../jobs/params';
import { modelFiles } from '../models/workflows';
import { system } from './system.svelte';

export function painter() {
  const context = system.taskContext(REPAINT_TASK);
  const model = system.taskModel(REPAINT_TASK);
  const files = context && model ? modelFiles(context.worker, model.id)?.state : undefined;
  return {
    model,
    offered: system.offers(REPAINT_TASK),
    missing: files === 'missing' || files === 'partial',
    paintsMaterials: repaintsMaterials(model?.id)
  };
}

/** The options as they can run now: no 3D repaint where no worker offers it. */
export function repaintable<T extends { repaint: boolean }>(options: T): T {
  return options.repaint && !system.offers(REPAINT_TASK) ? { ...options, repaint: false } : options;
}

/** Whether a 3D repaint asked for in `options` would wait for its painter's files. */
export function painterMissing(options: { repaint: boolean }): boolean {
  return options.repaint && system.offers(REPAINT_TASK) && painter().missing;
}
