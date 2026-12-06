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

<ManagementDialog panel="models" title={t('modelsTitle')} subtitle={t('modelsManageHint')}>
  {#if models.length === 0}<p class="hint" role="status">{t('modelsEmpty')}</p>{/if}
  <div class="model-catalogue">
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
  </div>
</ManagementDialog>

<style>
  .model-catalogue {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 17.5rem), 1fr));
    align-items: start;
    gap: var(--space-4);
  }
  .model-group {
    min-width: 0;
  }
  h3 {
    margin-bottom: var(--space-2);
    color: var(--muted);
    font-size: 0.75rem;
    letter-spacing: 0.05em;
    text-transform: uppercase;
  }
  .model-grid {
    display: grid;
    gap: var(--space-2);
  }
</style>
