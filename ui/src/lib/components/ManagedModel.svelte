<script lang="ts">
  import { tick, type Snippet } from 'svelte';
  import type { ModelDescriptor, WorkerInfo } from '../api/types';
  import { diskSize, fileLabels } from '../models/presentation';
  import { leftToDownloadMb, modelEntry } from '../models/workflows';
  import { fits } from '../stage/memory';
  import { huggingFace } from '../state/hugging-face.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
  import LicenceBadge from './LicenceBadge.svelte';
  import ModelTransfer from './ModelTransfer.svelte';
  import ModelUse from './ModelUse.svelte';

  let {
    model,
    worker,
    compact = false,
    chooseRole,
    active = false,
    consentOnDownload = false,
    children
  }: {
    model: ModelDescriptor;
    worker: WorkerInfo;
    compact?: boolean;
    chooseRole?: string;
    active?: boolean;
    consentOnDownload?: boolean;
    children?: Snippet;
  } = $props();

  const fitLabel = {
    full: 'modelFitsFull',
    reduced: 'modelFitsReduced',
    none: 'modelDoesNotFit',
    unknown: 'modelFitsUnknown'
  } as const;
  const id = $props.id();

  let pending = $state(false);
  let confirming = $state<'delete' | 'download'>();
  let failure = $state('');
  let cancelButton = $state<HTMLButtonElement>();
  let deleteButton = $state<HTMLButtonElement>();
  let downloadButton = $state<HTMLButtonElement>();

  const entry = $derived(modelEntry(worker, model));
  const left = $derived(leftToDownloadMb(model, entry.files));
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
    confirming = 'delete';
    failure = '';
    await tick();
    cancelButton?.focus();
  }

  async function askDownload() {
    if (!canDownload) return;
    if (!consentOnDownload || model.licence.commercial_use !== 'forbidden') {
      await manage('downloadModel');
      return;
    }
    confirming = 'download';
    failure = '';
    await tick();
    cancelButton?.focus();
  }

  async function cancel() {
    if (pending) return;
    const action = confirming;
    confirming = undefined;
    await tick();
    (action === 'delete' ? deleteButton : downloadButton)?.focus();
  }

  async function manage(action: 'downloadModel' | 'deleteModel') {
    if (action === 'downloadModel' ? !canDownload : !canDelete) return;
    pending = true;
    failure = '';
    try {
      await system.manageFiles(action, worker.name, model.id, t('modelActionFailed'));
      confirming = undefined;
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

<article
  class="managed-model"
  class:compact
  class:active
  class:fileless={!entry.hasFiles}
  data-model-id={model.id}
  data-state={entry.state}
  aria-labelledby={id}
>
  <div class="model-main">
    <div class="name">
      <h5 {id} tabindex="-1">
        {compact ? (model.variant?.toUpperCase() ?? model.title) : model.title}
      </h5>
      <LicenceBadge use={model.licence.commercial_use} compact />
    </div>
    {#if model.summary}<p class="summary">{model.summary}</p>{/if}
    <div class="model-facts">
      {#if model.licence.url}
        <a href={model.licence.url} target="_blank" rel="noopener noreferrer">
          {model.licence.name}
        </a>
      {:else}
        <span>{model.licence.name}</span>
      {/if}
      {#if entry.hasFiles}
        <span class="fit" data-fit={fit}>
          {#if fit === 'none' || fit === 'reduced'}<Icon name="warning" />{/if}
          {t(fitLabel[fit])}
        </span>
      {/if}
    </div>
  </div>

  {#if entry.hasFiles}
    <div class="model-size num">
      {#if entry.files && entry.files.state !== 'missing'}
        <span>{t('filesSizeOnDisk', { size: diskSize(entry.files.disk_mb) })}</span>
      {/if}
      {#if entry.files?.state !== 'complete'}
        <span>
          {left === undefined
            ? t('filesSizeUnknown')
            : t('filesSizeToDownload', { size: diskSize(left) })}
        </span>
      {/if}
    </div>
  {/if}

  <div class="row-actions">
    {#if entry.hasFiles}
      <span class="file-state" role="status">
        {#if entry.state === 'complete'}<Icon name="check" />
        {:else if entry.state === 'running'}<span class="pending-ring" aria-hidden="true"></span>
        {:else}<i aria-hidden="true"></i>{/if}
        {t(fileLabels[entry.state])}
      </span>
    {/if}

    {#if chooseRole}
      <ModelUse role={chooseRole} id={model.id} title={model.title} {active} />
    {/if}
    {#if entry.hasFiles && !confirming}
      <div class="actions">
        <button
          class="btn tiny ghost download"
          type="button"
          bind:this={downloadButton}
          aria-disabled={!canDownload}
          onclick={askDownload}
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
    {#if entry.fetch.state === 'failed' && model.access_url}
      <div class="detail">
        <button class="link" type="button" onclick={() => huggingFace.reveal()}>
          {t('hfAdd')}
        </button>
      </div>
    {/if}
  {/if}

  {#if confirming === 'download'}
    <div class="confirm detail" role="group" aria-labelledby={id + '-consent'}>
      <p id={id + '-consent'}>{t('modelsConsentTitle')}</p>
      <p>{t('animateNonCommercial', { model: model.title, licence: model.licence.name })}</p>
      <div class="actions">
        <button class="btn tiny ghost" type="button" bind:this={cancelButton} onclick={cancel}>
          {t('cancel')}
        </button>
        <button
          class="btn tiny primary"
          type="button"
          aria-disabled={!canDownload}
          onclick={() => void manage('downloadModel')}
        >
          {t('modelsConsentDownload')}
        </button>
      </div>
    </div>
  {:else if confirming === 'delete'}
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
          onclick={cancel}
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
  {@render children?.()}
</article>

<style>
  .managed-model {
    --status-color: var(--muted);
    display: grid;
    grid-template-columns: minmax(0, 1fr) fit-content(11rem) minmax(14rem, 26%);
    align-items: center;
    gap: 8px 14px;
    padding: 12px 14px;
    border: 1px solid var(--line);
    border-radius: calc(12px * var(--r));
    background: var(--surface-2);
    transition: border-color 0.15s;
  }
  .managed-model:hover,
  .managed-model:focus-within {
    border-color: var(--line-strong);
  }
  .managed-model.active {
    border-color: var(--accent);
  }
  .managed-model.fileless {
    grid-template-columns: minmax(0, 1fr) auto;
  }
  .managed-model.compact {
    gap: 4px 10px;
    padding: 5px 9px;
    border-radius: calc(8px * var(--r));
    background: var(--surface);
  }
  .compact h5 {
    font-family: var(--font-num);
    font-size: 0.75rem;
  }
  .summary {
    color: var(--muted);
    font-size: 0.78125rem;
    line-height: 1.4;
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
  .link {
    padding: 0;
    border: 0;
    background: none;
    color: var(--accent);
    font-size: 0.78125rem;
    text-decoration: underline;
    cursor: pointer;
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
    .fileless .row-actions {
      grid-column: auto;
    }
    .model-size {
      max-width: 25vw;
    }
    .managed-model.compact {
      grid-template-columns: minmax(0, 1fr) minmax(0, auto);
    }
  }
</style>
