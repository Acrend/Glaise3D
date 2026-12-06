<script lang="ts">
  import { tick } from 'svelte';
  import type { ModelDescriptor, WorkerInfo } from '../api/types';
  import { diskSize, fileLabels } from '../models/presentation';
  import { modelEntry } from '../models/workflows';
  import { fits } from '../stage/memory';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
  import LicenceBadge from './LicenceBadge.svelte';
  import ModelTransfer from './ModelTransfer.svelte';

  let { model, worker }: { model: ModelDescriptor; worker: WorkerInfo } = $props();

  const fitLabel = {
    full: 'modelFitsFull',
    reduced: 'modelFitsReduced',
    none: 'modelDoesNotFit',
    unknown: 'modelFitsUnknown'
  } as const;
  const id = $props.id();

  let pending = $state(false);
  let confirming = $state(false);
  let failure = $state('');
  let cancelButton = $state<HTMLButtonElement>();
  let deleteButton = $state<HTMLButtonElement>();
  let downloadButton = $state<HTMLButtonElement>();

  const entry = $derived(modelEntry(worker, model));
  const fit = $derived(fits(model, system.budget));
  const disabled = $derived(
    !entry.files ||
      !worker.reachable ||
      !!worker.status?.busy ||
      system.managingFiles(worker.name) ||
      pending
  );
  const canDownload = $derived(!disabled && entry.files?.state !== 'complete');
  const canDelete = $derived(!disabled && entry.files?.state !== 'missing');

  async function askDelete() {
    if (!canDelete) return;
    confirming = true;
    failure = '';
    await tick();
    cancelButton?.focus();
  }

  async function cancelDelete() {
    if (pending) return;
    confirming = false;
    await tick();
    deleteButton?.focus();
  }

  async function manage(action: 'downloadModel' | 'deleteModel') {
    if (action === 'downloadModel' ? !canDownload : !canDelete) return;
    pending = true;
    failure = '';
    try {
      await system.manageFiles(action, worker.name, model.id, t('modelActionFailed'));
      confirming = false;
      if (action === 'deleteModel') {
        await tick();
        if (document.activeElement === document.body)
          downloadButton?.focus({ preventScroll: true });
      }
    } catch (error) {
      failure = error instanceof Error ? error.message : t('modelActionFailed');
    } finally {
      pending = false;
    }
  }
</script>

<article class="managed-model" data-state={entry.state} aria-labelledby={id}>
  <div class="model-main">
    <div class="name">
      <h5 {id}>{model.title}</h5>
      <LicenceBadge use={model.licence.commercial_use} subtle />
    </div>
    <div class="model-facts">
      {#if model.licence.url}
        <a href={model.licence.url} target="_blank" rel="noopener noreferrer">
          {model.licence.name}
        </a>
      {:else}
        <span>{model.licence.name}</span>
      {/if}
      <span class="fit" data-fit={fit}>
        {#if fit === 'none' || fit === 'reduced'}<Icon name="warning" />{/if}
        {t(fitLabel[fit])}
      </span>
    </div>
  </div>

  <div class="model-size num">
    {#if entry.files && entry.files.state !== 'missing'}
      <span>{t('filesSizeOnDisk', { size: diskSize(entry.files.disk_mb) })}</span>
    {/if}
    {#if entry.files?.state !== 'complete'}
      <span>
        {model.download_mb == null
          ? t('filesSizeUnknown')
          : t('filesSizeToDownload', { size: diskSize(model.download_mb) })}
      </span>
    {/if}
  </div>

  <div class="row-actions">
    <span class="file-state" role="status">
      {#if entry.state === 'complete'}<Icon name="check" />
      {:else if entry.state === 'running'}<span class="pending-ring" aria-hidden="true"></span>
      {:else}<i aria-hidden="true"></i>{/if}
      {t(fileLabels[entry.state])}
    </span>

    {#if !confirming}
      <div class="actions">
        <button
          class="btn tiny ghost download"
          type="button"
          bind:this={downloadButton}
          aria-disabled={!canDownload}
          onclick={() => void manage('downloadModel')}
        >
          <Icon name="download" />{t(entry.state === 'partial' ? 'modelResume' : 'modelDownload')}
        </button>
        <button
          class="btn tiny ghost"
          type="button"
          bind:this={deleteButton}
          aria-disabled={!canDelete}
          onclick={askDelete}
        >
          <Icon name="delete" />{t('modelDelete')}
        </button>
      </div>
    {/if}
  </div>

  {#if entry.fetch && entry.state !== 'complete'}
    <div class="detail"><ModelTransfer fetch={entry.fetch} title={model.title} /></div>
  {/if}

  {#if confirming}
    <div
      class="confirm detail"
      role="group"
      aria-label={t('modelDeleteQuestion', { model: model.title })}
    >
      <p>{t('modelDeleteQuestion', { model: model.title })}</p>
      <div class="actions">
        <button
          class="btn tiny ghost"
          type="button"
          bind:this={cancelButton}
          aria-disabled={pending}
          onclick={cancelDelete}
        >
          {t('cancel')}
        </button>
        <button
          class="btn tiny ghost danger"
          type="button"
          aria-disabled={!canDelete}
          onclick={() => void manage('deleteModel')}
        >
          {t('modelDelete')}
        </button>
      </div>
    </div>
  {/if}
  {#if failure}<p class="error-text detail" role="alert">{failure}</p>{/if}
</article>

<style>
  .managed-model {
    --status-color: var(--muted);
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(100px, max-content) max-content;
    align-items: center;
    gap: 8px 14px;
    padding: 12px 14px;
    border: 1px solid var(--line);
    border-radius: calc(12px * var(--r));
    background: var(--surface-2);
    transition: border-color 0.15s;
  }
  .managed-model:focus-within {
    border-color: var(--line-strong);
  }
  .managed-model[data-state='complete'] {
    --status-color: var(--ok);
  }
  .managed-model[data-state='partial'] {
    --status-color: var(--warn);
  }
  .managed-model[data-state='running'] {
    --status-color: var(--accent);
  }
  .model-main,
  .model-size {
    display: grid;
    gap: 4px;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .name,
  .model-facts,
  .row-actions,
  .actions {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 4px 8px;
  }
  h5 {
    margin: 0;
    font-size: 0.875rem;
  }
  .model-facts,
  .model-size {
    font-size: 0.75rem;
    color: var(--muted);
  }
  .model-facts a {
    color: inherit;
    text-decoration: underline;
  }
  .model-size {
    text-align: right;
  }
  .row-actions {
    justify-content: flex-end;
  }
  .file-state,
  .fit {
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }
  .file-state {
    color: var(--status-color);
    font-size: 0.75rem;
    font-weight: 600;
  }
  .file-state i {
    width: 8px;
    height: 8px;
    border: 1px solid currentColor;
    border-radius: 50%;
  }
  [data-state='partial'] .file-state i {
    background: linear-gradient(90deg, currentColor 50%, transparent 50%);
  }
  .file-state :global(svg),
  .fit :global(svg) {
    width: 14px;
    height: 14px;
  }
  .file-state .pending-ring {
    width: 13px;
    height: 13px;
    margin: 0;
  }
  .fit[data-fit='reduced'] {
    color: color-mix(in srgb, var(--warn) 58%, var(--text));
  }
  .fit[data-fit='none'] {
    color: var(--danger);
  }
  .download:not([aria-disabled='true']) {
    background: var(--accent-soft);
    border-color: color-mix(in srgb, var(--accent) 60%, var(--line));
  }
  .download:not([aria-disabled='true']):hover {
    border-color: var(--accent);
  }
  .download:not([aria-disabled='true']) :global(svg) {
    color: var(--accent);
  }
  [aria-disabled='true'] {
    opacity: 0.45;
    cursor: not-allowed;
  }
  .detail {
    grid-column: 1 / -1;
  }
  .confirm {
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: var(--r-control);
    padding: var(--space-2);
  }
  .confirm p {
    margin-bottom: var(--space-2);
  }
  .danger {
    color: var(--danger);
  }
  @media (max-width: 980px) {
    .managed-model {
      grid-template-columns: minmax(0, 1fr) minmax(0, auto);
      gap: 8px 12px;
    }
    .row-actions {
      grid-column: 1 / -1;
      justify-content: flex-start;
    }
    .model-size {
      max-width: 23vw;
    }
  }
</style>
