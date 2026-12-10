// What can follow a model on this machine, and the painter a 3D repaint runs with: the repaint
// model chosen in the interface, or the task's own. Its files are downloaded from the Models
// window only (UltraTex asks for its licence to be accepted first), so a form that would chain a
// repaint without them sends the person there instead of asking for a job that would fail.
import {
  HEAD_TASKS,
  PROJECT_TASK,
  REPAINT_TASK,
  repaintViewSize,
  repaintsMaterials
} from '../jobs/params';
import { runnable, tickedSteps, type PostAbilities, type PostProcess } from '../jobs/post-process';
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

/**
 * The post-process steps the workers offer. `follow` is false where no job can follow the model
 * (the pieces of a character are assembled from their models): only the 2D projection of the
 * generation itself is left.
 */
export function postAbilities(follow = true): PostAbilities {
  return {
    head: follow && HEAD_TASKS.every((name) => system.offers(name)),
    repaint: follow && system.offers(REPAINT_TASK),
    project: follow && system.offers(PROJECT_TASK)
  };
}

/**
 * The options as they can run now: only the post-process steps the workers offer stay ticked,
 * and the repaint keeps a larger view size only if the painter chosen now offers it.
 */
export function runnableOptions<T extends { post: PostProcess; repaintViewSize?: number }>(
  options: T,
  follow = true
): T {
  return {
    ...options,
    post: runnable(options.post, postAbilities(follow)),
    repaintViewSize: repaintViewSize(painter().model?.id, options.repaintViewSize)
  };
}

/** Whether a 3D repaint asked for in `options` would wait for its painter's files. */
export function painterMissing(options: { post: PostProcess }): boolean {
  return (
    tickedSteps(options.post).includes('3d') && system.offers(REPAINT_TASK) && painter().missing
  );
}
