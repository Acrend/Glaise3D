<script lang="ts">
  import { diskSize } from '../models/presentation';
  import { catalogue, resolveWorkflows } from '../models/workflows';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import ManagementDialog from './ManagementDialog.svelte';
  import ManagedModel from './ManagedModel.svelte';
  import WorkflowCard from './WorkflowCard.svelte';

  const stages = [
    ['image', 'modelsStageImage'],
    ['shape', 'modelsStageShape'],
    ['judge', 'modelsStageJudge'],
    ['rig', 'modelsStageRig'],
    ['animation', 'modelsStageAnimation'],
    ['other', 'modelsStageOther']
  ] as const;

  const models = $derived(catalogue(system.workers));
  const workflows = $derived(resolveWorkflows(system.workers));
  const installed = $derived(models.filter(({ files }) => files?.state === 'complete').length);
  const diskTotal = $derived(models.reduce((sum, { files }) => sum + (files?.disk_mb ?? 0), 0));
  const hasDiskReport = $derived(models.some(({ files }) => files !== undefined));
  const hasFullDiskReport = $derived(models.every(({ files }) => files !== undefined));
  const digits = $derived(new Intl.NumberFormat(language.current));

  function groupOf(stage: (typeof stages)[number][0]) {
    return models.filter(({ kind }) =>
      stage === 'other'
        ? !stages.some(([name]) => name === kind && name !== 'other')
        : kind === stage
    );
  }
</script>

<ManagementDialog panel="models" title={t('modelsTitle')} subtitle={t('modelsManageHint')}>
  <div class="model-catalogue">
    {#if system.mode === 'demo'}
      <p class="demo-notice"><strong>{t('modelsDemoTitle')}</strong> {t('modelsDemoText')}</p>
    {/if}

    {#if workflows.length}
      <section aria-labelledby="workflows-title">
        <div class="section-head">
          <h3 id="workflows-title">{t('workflowsTitle')}</h3>
          <small>{t('workflowsHint')}</small>
        </div>
        <div class="workflows">
          {#each workflows as workflow (workflow.id)}
            <WorkflowCard {workflow} />
          {/each}
        </div>
      </section>
    {/if}

    {#if models.length}
      <section aria-labelledby="individual-models-title">
        <div class="section-head">
          <h3 id="individual-models-title">{t('modelsIndividual')}</h3>
          <small>{t('modelsIndividualHint')}</small>
        </div>
        {#each stages as [stage, label] (stage)}
          {@const group = groupOf(stage)}
          {#if group.length}
            <section class="model-group" aria-labelledby={`models-stage-${stage}`}>
              <h4 id={`models-stage-${stage}`}>{t(label)}</h4>
              <div class="model-rows">
                {#each group as { model, worker } (worker.name + '/' + model.id)}
                  <ManagedModel {worker} {model} />
                {/each}
              </div>
            </section>
          {/if}
        {/each}
      </section>
    {:else}
      <p class="hint" role="status">{t('modelsEmpty')}</p>
    {/if}
  </div>

  {#snippet footer()}
    {#if models.length && hasDiskReport}
      <div class="disk-summary">
        <span>
          {t('modelsDiskCount', {
            installed: digits.format(installed),
            total: digits.format(models.length)
          })}
        </span>
        <span class="num">
          {hasFullDiskReport
            ? diskSize(diskTotal)
            : t('modelsReportedDiskSize', { size: diskSize(diskTotal) })}
        </span>
      </div>
    {/if}
  {/snippet}
</ManagementDialog>

<style>
  .model-catalogue {
    display: flex;
    flex-direction: column;
    gap: 18px;
  }
  .demo-notice {
    padding: 10px 12px;
    border: 1px solid color-mix(in srgb, var(--warn) 55%, transparent);
    border-radius: calc(10px * var(--r));
    background: color-mix(in srgb, var(--warn) 11%, transparent);
    font-size: 0.78125rem;
    line-height: 1.5;
  }
  .section-head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 2px 10px;
    margin-bottom: 10px;
  }
  .section-head h3 {
    font-size: 0.96875rem;
    font-weight: 800;
    letter-spacing: -0.01em;
  }
  .section-head small {
    color: var(--muted);
    font-size: 0.78125rem;
  }
  .workflows {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
    gap: 10px;
  }
  .model-group + .model-group {
    margin-top: 12px;
  }
  .model-group h4 {
    margin: 0 0 6px;
    color: var(--muted);
    font-size: 0.8125rem;
    font-weight: 700;
  }
  .model-rows {
    display: grid;
    gap: 8px;
  }
  .disk-summary {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 18px;
    padding: 13px 16px;
    border-top: 1px solid var(--line);
    color: var(--muted);
    font-size: 0.78125rem;
  }
  @media (max-width: 980px) {
    .model-catalogue {
      gap: 16px;
    }
    .workflows {
      grid-template-columns: minmax(0, 1fr);
    }
    .disk-summary {
      padding: 10px 12px calc(10px + env(safe-area-inset-bottom));
    }
  }
</style>
