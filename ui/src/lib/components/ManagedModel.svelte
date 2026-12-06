<script lang="ts">
  import { tick } from 'svelte';
  import type { FilesState, ModelDescriptor, WorkerInfo } from '../api/types';
  import type { MessageKey } from '../i18n';
  import { fits } from '../stage/memory';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
  import LicenceBadge from './LicenceBadge.svelte';

  let { model, worker }: { model: ModelDescriptor; worker: WorkerInfo } = $props();

  const fileLabel = {
    missing: 'filesMissing',
    partial: 'filesPartial',
    complete: 'filesComplete'
  } as const satisfies Record<FilesState, MessageKey>;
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

  const files = $derived(worker.status?.files?.find((entry) => entry.model === model.id));
  const last = $derived(worker.status?.job);
  const fetch = $derived(last?.kind === 'fetch' && last.model === model.id ? last : undefined);
  const downloading = $derived(fetch?.state === 'running');
  const fit = $derived(fits(model, system.budget));
  const disabled = $derived(!files || !!worker.status?.busy || pending);
  const canDownload = $derived(!disabled && files?.state !== 'complete');
  const canDelete = $derived(!disabled && files?.state !== 'missing');
  const fileState = $derived(downloading ? 'running' : (files?.state ?? 'unknown'));
  const digits = $derived(new Intl.NumberFormat(language.current, { maximumFractionDigits: 1 }));
  const percent = $derived(new Intl.NumberFormat(language.current, { style: 'percent' }));

  function size(amount: number): string {
    return amount < 1024
      ? t('memoryMib', { value: digits.format(amount) })
      : t('memoryGib', { value: digits.format(amount / 1024) });
  }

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
      await system.manageFiles(action, model.id, t('modelActionFailed'));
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

<article class="managed-model" data-state={fileState} aria-labelledby={id}>
  <header>
    <h4 {id}>{model.title}</h4>
    <span class="file-state" role="status">
      {#if fileState === 'complete'}<Icon name="check" />
      {:else if fileState === 'running'}<span class="pending-ring" aria-hidden="true"></span>
      {:else}<i aria-hidden="true"></i>{/if}
      {t(downloading ? 'filesDownloading' : files ? fileLabel[files.state] : 'filesUnknown')}
    </span>
  </header>

  <div class="model-facts">
    {#if model.licence.url}
      <a href={model.licence.url} target="_blank" rel="noopener noreferrer">{model.licence.name}</a>
    {:else}
      <span>{model.licence.name}</span>
    {/if}
    <LicenceBadge use={model.licence.commercial_use} />
  </div>

  <div class="model-facts">
    <span class="fit" data-fit={fit}>
      {#if fit === 'none' || fit === 'reduced'}<Icon name="warning" />{/if}
      {t(fitLabel[fit])}
    </span>
    {#if files && files.state !== 'missing'}
      <span class="num">{t('filesSizeOnDisk', { size: size(files.disk_mb) })}</span>
    {/if}
    {#if files?.state !== 'complete'}
      <span class="num">
        {model.download_mb == null
          ? t('filesSizeUnknown')
          : t('filesSizeToDownload', { size: size(model.download_mb) })}
      </span>
    {/if}
  </div>

  <div class="transfer">
    {#if downloading && fetch}
      <div class="progress-row">
        <progress
          class="inline-progress"
          max={1}
          value={fetch.progress.fraction}
          aria-label={t('filesDownloading')}
        ></progress>
        <span class="num">{percent.format(fetch.progress.fraction)}</span>
      </div>
    {:else if fetch?.state === 'failed' && files?.state !== 'complete'}
      <p class="error-text" role="alert">{fetch.error?.message ?? t('modelDownloadFailed')}</p>
    {:else if fetch?.state === 'cancelled'}
      <p class="hint" aria-live="polite">{t('modelDownloadCancelled')}</p>
    {/if}
  </div>

  {#if confirming}
    <div class="confirm" role="group" aria-label={t('modelDeleteQuestion', { model: model.title })}>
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
  {:else}
    <div class="actions">
      <button
        class="btn tiny ghost download"
        type="button"
        bind:this={downloadButton}
        aria-disabled={!canDownload}
        onclick={() => void manage('downloadModel')}
      >
        <Icon name="download" />{t('modelDownload')}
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
  {#if failure}<p class="error-text" role="alert">{failure}</p>{/if}
</article>

<style>
  .managed-model {
    --status-color: var(--muted);
    display: grid;
    gap: var(--space-2);
    padding: var(--space-3);
    background: var(--surface-2);
    border: 1px solid var(--line);
    border-radius: var(--r-card);
    transition:
      background 0.15s,
      border-color 0.15s;
  }
  .managed-model[data-state='complete'] {
    --status-color: var(--ok);
  }
  .managed-model[data-state='missing'],
  .managed-model[data-state='partial'] {
    --status-color: var(--warn);
  }
  .managed-model[data-state='running'] {
    --status-color: var(--accent);
    background: color-mix(in srgb, var(--accent) 6%, var(--surface-2));
  }
  .managed-model:is([data-state='missing'], [data-state='partial'], [data-state='running']) {
    border-color: color-mix(in srgb, var(--status-color) 45%, var(--line));
  }
  header,
  .model-facts,
  .progress-row,
  .actions {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: var(--space-1) var(--space-2);
  }
  header {
    justify-content: space-between;
    align-items: baseline;
  }
  h4 {
    margin: 0;
    font-size: 0.9375rem;
    overflow-wrap: anywhere;
  }
  .model-facts {
    font-size: 0.75rem;
    color: var(--muted);
  }
  .model-facts a {
    color: var(--text);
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
    font-weight: 700;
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
  .fit[data-fit='none'],
  .fit[data-fit='reduced'] {
    padding: 2px var(--space-2);
    border-radius: var(--r-control);
    border: 1px solid currentColor;
    color: var(--warn);
  }
  .fit[data-fit='none'] {
    color: var(--danger);
    background: color-mix(in srgb, var(--danger) 9%, var(--surface));
  }
  .transfer {
    display: grid;
    align-items: center;
    min-height: 1.125rem;
  }
  .progress-row {
    flex-wrap: nowrap;
    color: var(--status-color);
  }
  progress {
    flex: 1;
    min-width: 0;
  }
  .download:not([aria-disabled='true']) {
    color: var(--text);
    background: var(--accent-soft);
    border-color: color-mix(in srgb, var(--accent) 60%, var(--line));
  }
  .download:not([aria-disabled='true']) :global(svg) {
    color: var(--accent);
  }
  [aria-disabled='true'] {
    opacity: 0.45;
    cursor: not-allowed;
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
</style>
