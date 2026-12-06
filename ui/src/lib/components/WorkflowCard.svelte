<script lang="ts">
  import { tick } from 'svelte';
  import { diskSize, fileLabels } from '../models/presentation';
  import type { Workflow } from '../models/workflows';
  import { choices } from '../state/choices.svelte';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
  import ModelTransfer from './ModelTransfer.svelte';

  let { workflow, active }: { workflow: Workflow; active: boolean } = $props();

  const licenceLabels = {
    allowed: 'workflowLicenceAllowed',
    conditional: 'workflowLicenceConditional',
    forbidden: 'workflowLicenceForbidden'
  } as const;

  const id = $props.id();
  let downloadButton = $state<HTMLButtonElement>();
  let cancelButton = $state<HTMLButtonElement>();
  let confirming = $state(false);
  let submitting = $state(false);
  let failure = $state('');

  const list = $derived(new Intl.ListFormat(language.current));
  const digits = $derived(new Intl.NumberFormat(language.current));
  const complete = $derived(workflow.installed === workflow.models.length);
  const downloading = $derived(workflow.models.some(({ state }) => state === 'running'));
  const busy = $derived(
    submitting ||
      workflow.needed.some(
        ({ worker }) =>
          !worker.reachable || worker.status?.busy || system.managingFiles(worker.name)
      )
  );
  const restricted = $derived(
    workflow.needed.filter(({ model }) => model.licence.commercial_use === 'forbidden')
  );
  const resume = $derived(workflow.needed.every(({ state }) => state === 'partial'));
  const action = $derived(
    workflow.remaining === undefined
      ? t(resume ? 'modelResume' : 'workflowDownload')
      : t(resume ? 'workflowResumeSize' : 'workflowDownloadSize', {
          size: diskSize(workflow.remaining)
        })
  );

  $effect(() => {
    if (system.panel !== 'models') confirming = false;
  });

  async function askDownload() {
    if (!restricted.length) {
      await download();
      return;
    }
    confirming = true;
    failure = '';
    await tick();
    cancelButton?.focus();
  }

  async function cancelDownload() {
    confirming = false;
    await tick();
    downloadButton?.focus();
  }

  async function download() {
    if (busy || downloading || !workflow.needed.length) return;
    confirming = false;
    submitting = true;
    failure = '';
    try {
      await system.downloadWorkflow(workflow.needed, t('modelActionFailed'));
    } catch (error) {
      failure = error instanceof Error ? error.message : t('modelActionFailed');
    } finally {
      submitting = false;
    }
  }
</script>

<article aria-labelledby={id} class:active>
  <header>
    <h4 {id}>{t(workflow.title)}</h4>
    {#if workflow.id === 'default'}<span class="recommended num">
        {t('workflowRecommended')}
      </span>{/if}
    <span class="count num">
      {t('workflowInstalled', {
        installed: digits.format(workflow.installed),
        total: digits.format(workflow.models.length)
      })}
    </span>
  </header>

  <p class="description">{t(workflow.description)}</p>

  <ul>
    {#each workflow.models as { model, files, state, fetch } (model.id)}
      <li data-state={state}>
        <div class="model">
          <span
            class="dot"
            role="img"
            aria-label={t(fileLabels[state])}
            title={t(fileLabels[state])}
          ></span>
          <span class="model-name">{model.title}</span>
          {#if files && state === 'complete'}
            <span class="size num">{diskSize(files.disk_mb)}</span>
          {:else if model.download_mb != null}
            <span class="size num">{diskSize(model.download_mb)}</span>
          {:else}
            <span class="size">{t('filesSizeUnknown')}</span>
          {/if}
        </div>
        {#if fetch && state !== 'complete'}
          <ModelTransfer {fetch} title={model.title} />
        {/if}
      </li>
    {/each}
    {#each workflow.schemaOnly as option (option)}
      <li><span class="model-name">{option}</span></li>
    {/each}
  </ul>

  {#if workflow.models.length}
    <p class="licence" data-use={workflow.licence.level}>
      <span class="dot" aria-hidden="true"></span>
      <span>{t(licenceLabels[workflow.licence.level])}</span>
      {#if workflow.licence.causes.length}
        <small>{t('workflowLicenceCause', { models: list.format(workflow.licence.causes) })}</small>
      {/if}
    </p>
  {/if}

  <footer>
    {#if confirming && restricted.length && !downloading}
      <div class="consent" role="group" aria-labelledby={id + '-consent'}>
        <p id={id + '-consent'}>{t('modelsConsentTitle')}</p>
        {#each restricted as { model } (model.id)}
          <p>{t('animateNonCommercial', { model: model.title, licence: model.licence.name })}</p>
          {#if model.licence.url}
            <a href={model.licence.url} target="_blank" rel="noopener noreferrer">
              {t('licenceLink')}
            </a>
          {/if}
        {/each}
        <div class="consent-actions">
          <button
            class="btn tiny ghost"
            type="button"
            bind:this={cancelButton}
            onclick={cancelDownload}
          >
            {t('cancel')}
          </button>
          <button class="btn tiny primary" type="button" disabled={busy} onclick={download}>
            {t('modelsConsentDownload')}
          </button>
        </div>
      </div>
    {:else if downloading || submitting}
      <span class="download-status" role="status">
        <span class="pending-ring" aria-hidden="true"></span>{t('workflowDownloading')}
      </span>
    {:else if complete}
      <span class="installed"><Icon name="check" />{t('workflowEverythingInstalled')}</span>
    {:else if workflow.needed.length}
      <button
        class="btn tiny primary"
        type="button"
        bind:this={downloadButton}
        disabled={busy}
        onclick={askDownload}
      >
        <Icon name="download" />{action}
      </button>
    {:else}
      <span class="download-status">{t('filesUnknown')}</span>
    {/if}
    <button
      class="btn tiny ghost use"
      type="button"
      aria-pressed={active}
      onclick={() => choices.set(workflow.selected)}
    >
      {#if active}<Icon name="check" />{/if}
      {t(active ? 'modelInUse' : 'workflowUse')}
    </button>
    {#if failure && !complete}<p class="error-text" role="alert">{failure}</p>{/if}
  </footer>
</article>

<style>
  article {
    display: flex;
    min-width: 0;
    flex-direction: column;
    gap: 9px;
    padding: 13px;
    border: 1px solid var(--line);
    border-radius: calc(13px * var(--r));
    background: var(--surface-2);
    transition: border-color 0.15s;
  }
  article:hover,
  article:focus-within {
    border-color: var(--line-strong);
  }
  article.active {
    border-color: var(--accent);
    box-shadow: 0 0 0 1px var(--accent);
  }
  header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 8px;
  }
  h4 {
    margin: 0;
    font-size: 0.90625rem;
    font-weight: 800;
  }
  .recommended {
    padding: 1px 5px;
    border-radius: calc(5px * var(--r));
    background: var(--accent);
    color: var(--accent-ink);
    font-size: 0.625rem;
    font-weight: 700;
  }
  .count {
    margin-left: auto;
    color: var(--muted);
    font-size: 0.75rem;
  }
  .description {
    font-size: 0.78125rem;
    line-height: 1.45;
    color: var(--muted);
  }
  ul {
    display: grid;
    gap: 4px;
    padding: 8px 10px;
    margin: 0;
    list-style: none;
    border: 1px solid var(--line);
    border-radius: calc(9px * var(--r));
    background: var(--surface);
    font-size: 0.78125rem;
  }
  li {
    display: grid;
    gap: 4px;
    min-width: 0;
  }
  .model {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .model-name {
    overflow-wrap: anywhere;
  }
  .size {
    margin-left: auto;
    color: var(--muted);
    text-align: right;
    font-size: 0.75rem;
  }
  .size.num {
    white-space: nowrap;
  }
  .dot {
    flex: none;
    width: 9px;
    height: 9px;
    border: 1px solid var(--faint);
    border-radius: 50%;
    background: transparent;
  }
  [data-state='complete'] .dot {
    border-color: var(--ok);
    background: var(--ok);
  }
  [data-state='partial'] .dot {
    border-color: var(--warn);
    background: linear-gradient(90deg, var(--warn) 50%, transparent 50%);
  }
  [data-state='running'] .dot {
    border-color: var(--accent);
    background: var(--accent);
    animation: pulse 1.1s ease-in-out infinite;
  }
  .licence {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 6px;
    color: var(--ok);
    font-size: 0.75rem;
    font-weight: 600;
  }
  .licence[data-use='conditional'] {
    color: color-mix(in srgb, var(--warn) 58%, var(--text));
  }
  .licence[data-use='conditional'] .dot {
    background: var(--warn);
  }
  .licence[data-use='forbidden'] {
    color: var(--danger);
  }
  .licence .dot {
    width: 7px;
    height: 7px;
    border: 0;
    background: currentColor;
  }
  .licence small {
    color: var(--muted);
    font-weight: 400;
  }
  footer {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 12px;
    min-height: 30px;
    margin-top: auto;
    padding-top: 2px;
  }
  footer .btn {
    height: auto;
    min-height: 30px;
    max-width: 100%;
    white-space: normal;
    text-align: left;
    gap: 6px;
  }
  .use[aria-pressed='true'] {
    background: var(--accent-soft);
    color: var(--accent);
  }
  footer :global(svg) {
    flex: none;
    width: 14px;
    height: 14px;
  }
  .download-status,
  .installed {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    color: var(--muted);
    font-size: 0.78125rem;
    font-weight: 600;
  }
  .installed {
    color: var(--ok);
  }
  .pending-ring {
    width: 14px;
    height: 14px;
    margin: 0;
  }
  .consent {
    flex-basis: 100%;
    display: grid;
    gap: 6px;
    padding: 8px;
    border: 1px solid var(--line-strong);
    border-radius: var(--r-control);
    background: var(--surface);
    font-size: 0.78125rem;
  }
  .consent > p:first-child {
    color: var(--danger);
    font-weight: 700;
  }
  .consent-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
</style>
