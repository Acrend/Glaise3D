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
  const disabled = $derived(!files || worker.status?.busy || pending);
  const digits = $derived(new Intl.NumberFormat(language.current, { maximumFractionDigits: 1 }));
  const percent = $derived(new Intl.NumberFormat(language.current, { style: 'percent' }));

  function size(amount: number): string {
    return amount < 1024
      ? t('memoryMib', { value: digits.format(amount) })
      : t('memoryGib', { value: digits.format(amount / 1024) });
  }

  async function askDelete() {
    confirming = true;
    failure = '';
    await tick();
    cancelButton?.focus();
  }

  async function cancelDelete() {
    confirming = false;
    await tick();
    deleteButton?.focus();
  }

  async function manage(action: 'downloadModel' | 'deleteModel') {
    if (disabled) return;
    pending = true;
    failure = '';
    try {
      await system.manageFiles(action, model.id, t('modelActionFailed'));
      confirming = false;
      if (action === 'deleteModel') {
        pending = false;
        await tick();
        downloadButton?.focus();
      }
    } catch (error) {
      failure = error instanceof Error ? error.message : t('modelActionFailed');
    } finally {
      pending = false;
    }
  }
</script>

<article class="managed-model" aria-labelledby={id}>
  <header>
    <h4 {id}>{model.title}</h4>
    <span class="file-state" data-state={downloading ? 'running' : files?.state} role="status">
      <i aria-hidden="true"></i>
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
    <span class="fit" class:error-text={fit === 'none'}>{t(fitLabel[fit])}</span>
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

  {#if downloading && fetch}
    <div class="progress-row">
      <progress max={1} value={fetch.progress.fraction} aria-label={t('filesDownloading')}
      ></progress>
      <span class="num">{percent.format(fetch.progress.fraction)}</span>
    </div>
  {:else if fetch?.state === 'failed' && files?.state !== 'complete'}
    <p class="error-text" role="alert">{fetch.error?.message ?? t('modelDownloadFailed')}</p>
  {:else if fetch?.state === 'cancelled'}
    <p class="hint" role="status">{t('modelDownloadCancelled')}</p>
  {/if}

  {#if confirming}
    <div class="confirm" role="group" aria-label={t('modelDeleteQuestion', { model: model.title })}>
      <p>{t('modelDeleteQuestion', { model: model.title })}</p>
      <div class="actions">
        <button
          class="btn tiny ghost"
          type="button"
          bind:this={cancelButton}
          disabled={pending}
          onclick={cancelDelete}
        >
          {t('cancel')}
        </button>
        <button
          class="btn tiny ghost danger"
          type="button"
          {disabled}
          onclick={() => void manage('deleteModel')}
        >
          {t('modelDelete')}
        </button>
      </div>
    </div>
  {:else}
    <div class="actions">
      <button
        class="btn tiny ghost"
        type="button"
        bind:this={downloadButton}
        disabled={disabled || files?.state === 'complete'}
        onclick={() => void manage('downloadModel')}
      >
        <Icon name="download" />{t('modelDownload')}
      </button>
      <button
        class="btn tiny ghost"
        type="button"
        bind:this={deleteButton}
        disabled={disabled || files?.state === 'missing'}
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
    display: grid;
    gap: 9px;
    padding: 11px 13px;
    background: var(--surface-2);
    border: 1px solid var(--line);
    border-radius: var(--r-control);
  }
  header,
  .model-facts,
  .progress-row,
  .actions {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px 12px;
  }
  header {
    justify-content: space-between;
  }
  h4 {
    margin: 0;
    font-size: 15px;
    overflow-wrap: anywhere;
  }
  .model-facts {
    font-size: 12px;
    color: var(--muted);
  }
  .model-facts a {
    color: var(--text);
    text-decoration: underline;
  }
  .file-state {
    color: var(--muted);
    font-size: 12px;
  }
  .file-state i {
    display: inline-block;
    width: 7px;
    height: 7px;
    margin-inline-end: 4px;
    background: currentColor;
    border-radius: 50%;
  }
  .file-state[data-state='complete'] {
    color: var(--ok);
  }
  .file-state[data-state='partial'],
  .file-state[data-state='running'] {
    color: var(--info);
  }
  .progress-row {
    font-size: 12px;
  }
  progress {
    flex: 1;
    min-width: 90px;
    height: 8px;
    accent-color: var(--accent);
  }
  .confirm {
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: var(--r-control);
    padding: 9px;
  }
  p {
    margin: 0;
  }
  .confirm p {
    margin-bottom: 6px;
  }
  .danger {
    color: var(--danger);
  }
</style>
