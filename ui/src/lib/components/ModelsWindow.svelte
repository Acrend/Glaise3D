<script lang="ts">
  import { tick } from 'svelte';
  import { SECONDARY_PARAMETERS, roleOptions, workerTasks } from '../models/choices';
  import { distinctDiskMb } from '../models/disk';
  import { consentBeforeDownload, diskSize, roleTitle } from '../models/presentation';
  import { catalogue, resolveWorkflows } from '../models/workflows';
  import { choices } from '../state/choices.svelte';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import EngineList from './EngineList.svelte';
  import ManagementDialog from './ManagementDialog.svelte';
  import HuggingFaceToken from './HuggingFaceToken.svelte';
  import ManagedModel from './ManagedModel.svelte';
  import ModelUse from './ModelUse.svelte';
  import WorkflowCard from './WorkflowCard.svelte';

  const stages = [
    'image',
    'shape',
    ...SECONDARY_PARAMETERS.map(({ name }) => name),
    'repaint',
    'judge',
    'rig',
    'animation'
  ];
  const models = $derived(catalogue(system.workers));
  const options = $derived(roleOptions(workerTasks(system.workers)));
  const current = $derived(choices.resolved(system.workers));
  const roles = $derived(
    [...new Set([...stages, ...models.map(({ role }) => role), ...options.keys()])].filter(
      (role) => models.some((entry) => entry.role === role) || options.has(role)
    )
  );
  const workflows = $derived(resolveWorkflows(system.workers));
  const managed = $derived(models.filter(({ hasFiles }) => hasFiles));
  const installed = $derived(managed.filter(({ files }) => files?.state === 'complete').length);
  const diskTotal = $derived(distinctDiskMb(managed));
  const hasDiskReport = $derived(managed.some(({ files }) => files !== undefined));
  const hasFullDiskReport = $derived(managed.every(({ files }) => files !== undefined));
  const digits = $derived(new Intl.NumberFormat(language.current));
  let content = $state<HTMLDivElement>();

  $effect(() => {
    const target = system.modelTarget;
    if (system.panel !== 'models' || !target) return;
    void tick().then(() => {
      if (system.modelTarget !== target) return;
      const row = content?.querySelector<HTMLElement>(`[data-model-id="${CSS.escape(target)}"]`);
      const variants = row?.closest('details');
      if (variants) variants.open = true;
      row?.querySelector('h5')?.focus({ preventScroll: true });
      row?.scrollIntoView({ block: 'center' });
    });
  });
</script>

<ManagementDialog panel="models" title={t('modelsTitle')} subtitle={t('modelsManageHint')}>
  <div class="model-catalogue" bind:this={content}>
    {#if system.mode === 'demo'}
      <p class="demo-notice"><strong>{t('modelsDemoTitle')}</strong> {t('modelsDemoText')}</p>
    {/if}

    {#if system.engines}
      <EngineList engines={system.engines} />
    {/if}

    <HuggingFaceToken />

    {#if workflows.length}
      <section aria-labelledby="workflows-title">
        <div class="section-head">
          <h3 id="workflows-title">{t('workflowsTitle')}</h3>
          <small>{t('workflowsHint')}</small>
        </div>
        <div class="workflows">
          {#each workflows as workflow (workflow.id)}
            <WorkflowCard
              {workflow}
              active={Object.entries(workflow.selected).every(([role, id]) => current[role] === id)}
            />
          {/each}
        </div>
      </section>
    {/if}

    {#if roles.length}
      <section aria-labelledby="individual-models-title">
        <div class="section-head">
          <h3 id="individual-models-title">{t('modelsIndividual')}</h3>
          <small>{t('modelsIndividualHint')}</small>
        </div>
        {#each roles as role, index (role)}
          {@const group = models.filter((entry) => entry.role === role)}
          {@const base = group.filter(
            ({ model }) =>
              !model.variant_of ||
              !group.some(
                ({ model: parent }) => parent.id === model.variant_of && !parent.variant_of
              )
          )}
          {@const ids = options.get(role)}
          <section class="model-group" aria-labelledby={`models-stage-${index}`}>
            <h4 id={`models-stage-${index}`}>{roleTitle(role)}</h4>
            <div
              class="model-rows"
              role={ids?.size ? 'radiogroup' : undefined}
              aria-labelledby={ids?.size ? `models-stage-${index}` : undefined}
            >
              {#each base as entry (entry.worker.name + '/' + entry.model.id)}
                {@const variants = entry.model.variant_of
                  ? []
                  : group.filter(({ model }) => model.variant_of === entry.model.id)}
                <ManagedModel
                  model={entry.model}
                  worker={entry.worker}
                  chooseRole={ids?.has(entry.model.id) ? role : undefined}
                  active={current[role] === entry.model.id}
                  consentOnDownload={consentBeforeDownload(entry.model, ids)}
                >
                  {#if variants.length}
                    <details
                      class="variants"
                      open={variants.some(({ model }) => model.id === current[role])}
                    >
                      <summary>
                        {t('modelVariants')}
                        <small class="num">
                          {variants
                            .map(({ model }) => model.variant?.toUpperCase())
                            .filter(Boolean)
                            .join(' · ')}
                        </small>
                      </summary>
                      <ul>
                        {#each variants as { model, worker } (worker.name + '/' + model.id)}
                          <li>
                            <ManagedModel
                              {worker}
                              {model}
                              compact
                              chooseRole={ids?.has(model.id) ? role : undefined}
                              active={current[role] === model.id}
                              consentOnDownload={consentBeforeDownload(model, ids)}
                            />
                          </li>
                        {/each}
                      </ul>
                    </details>
                  {/if}
                </ManagedModel>
              {/each}
              {#each [...(ids ?? [])].filter((id) => !group.some(({ model }) => model.id === id)) as id (id)}
                <div class="enum-row" class:active={current[role] === id}>
                  <strong>{id}</strong>
                  <ModelUse {role} {id} title={id} active={current[role] === id} />
                </div>
              {/each}
            </div>
          </section>
        {/each}
      </section>
    {:else}
      <p class="hint" role="status">{t('modelsEmpty')}</p>
    {/if}
  </div>

  {#snippet footer()}
    {#if hasDiskReport}
      <div class="disk-summary">
        <span>
          {t('modelsDiskCount', {
            installed: digits.format(installed),
            total: digits.format(managed.length)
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
  .enum-row {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    padding: 8px 14px;
    border: 1px solid var(--line);
    border-radius: calc(12px * var(--r));
    background: var(--surface-2);
    overflow-wrap: anywhere;
  }
  .enum-row.active {
    border-color: var(--accent);
  }
  .variants {
    grid-column: 1 / -1;
    margin-top: 2px;
    border-top: 1px dashed var(--line);
    padding-top: 7px;
    font-size: 0.78125rem;
  }
  .variants summary {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 4px 8px;
    color: var(--muted);
    cursor: pointer;
    list-style: none;
  }
  .variants summary::-webkit-details-marker {
    display: none;
  }
  .variants summary::before {
    content: '';
    flex: none;
    align-self: center;
    width: 6px;
    height: 6px;
    border-right: 1.5px solid currentColor;
    border-bottom: 1.5px solid currentColor;
    transform: rotate(-45deg);
    transition: transform 0.15s;
  }
  .variants[open] summary::before {
    transform: rotate(45deg);
  }
  .variants small {
    color: var(--faint);
    font-size: 0.6875rem;
  }
  .variants ul {
    display: grid;
    gap: 4px;
    list-style: none;
    padding: 0;
    margin: 8px 0 0;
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
