<script lang="ts">
  import type { ModelDescriptor, WorkerInfo } from '../api/types';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import ManagementDialog from './ManagementDialog.svelte';
  import ManagedModel from './ManagedModel.svelte';

  const stages = [
    ['image', 'modelsStageImage'],
    ['shape', 'modelsStageShape'],
    ['judge', 'modelsStageJudge'],
    ['rig', 'modelsStageRig'],
    ['animation', 'modelsStageAnimation'],
    ['other', 'modelsStageOther']
  ] as const;
  type Stage = (typeof stages)[number][0];

  function stageOf(worker: WorkerInfo, model: ModelDescriptor): Stage {
    const task = worker.manifest?.tasks.find((task) => task.model === model.id)?.name;
    if (task?.endsWith('.review')) return 'judge';
    const family = task?.split('.')[0] ?? worker.name;
    return stages.find(([key]) => key === family)?.[0] ?? 'other';
  }

  const models = $derived(
    system.workers.flatMap((worker) =>
      (worker.manifest?.models ?? []).map((model) => ({
        worker,
        model,
        stage: stageOf(worker, model)
      }))
    )
  );
</script>

<ManagementDialog panel="models" title={t('modelsTitle')}>
  {#if models.length === 0}<p class="hint" role="status">{t('modelsEmpty')}</p>{/if}
  {#each stages as [stage, label] (stage)}
    {@const group = models.filter((entry) => entry.stage === stage)}
    {#if group.length}
      <section class="model-group" aria-labelledby={`models-stage-${stage}`}>
        <h3 id={`models-stage-${stage}`}>{t(label)}</h3>
        <div class="model-grid">
          {#each group as { model, worker } (worker.name + '/' + model.id)}
            <ManagedModel {worker} {model} />
          {/each}
        </div>
      </section>
    {/if}
  {/each}
</ManagementDialog>

<style>
  .model-group + .model-group {
    margin-top: 16px;
  }
  h3 {
    font-size: 13px;
    color: var(--muted);
    margin: 0 0 6px;
  }
  .model-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 290px), 1fr));
    gap: 10px;
  }
</style>
