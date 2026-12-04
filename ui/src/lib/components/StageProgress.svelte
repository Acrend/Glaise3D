<script lang="ts">
  import type { Job } from '../api/types';
  import { formatPercent } from '../format';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';

  let { job }: { job: Job } = $props();

  // The server may still answer "running" after a cancellation, until the worker reaches a
  // checkpoint. Remember the request so the button does not invite a second click.
  let cancelRequested = $state(false);

  const progress = $derived(job.progress);

  function cancel() {
    cancelRequested = true;
    jobs.cancel(job.id, t('errorCancel'));
  }
</script>

{#if job.state === 'queued'}
  <p>{t('queuedExplanation')}</p>
{:else if progress}
  <div class="progress">
    <p class="line">
      <!-- The label is the worker's own text, in the language it was asked for. -->
      <span class="label">{progress.label}</span>
      {#if progress.total > 0}
        <span class="step">{t('stepCounter', { step: progress.step, total: progress.total })}</span>
      {/if}
    </p>
    <div
      class="bar"
      role="progressbar"
      aria-label={t('progressLabel')}
      aria-valuemin="0"
      aria-valuemax="100"
      aria-valuenow={Math.round(progress.fraction * 100)}
    >
      <div class="fill" style:width="{Math.round(progress.fraction * 100)}%"></div>
    </div>
    <p class="hint">{formatPercent(progress.fraction, language.current)}</p>
  </div>
{/if}

<div>
  <button class="button" type="button" disabled={cancelRequested} onclick={cancel}>
    {cancelRequested ? t('cancelling') : t('cancel')}
  </button>
</div>

<style>
  .progress {
    display: flex;
    flex-direction: column;
    gap: var(--space-2);
  }

  .line {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: var(--space-2);
  }

  .label {
    font-weight: 600;
  }

  .step {
    color: var(--text-muted);
    font-variant-numeric: tabular-nums;
  }

  .bar {
    height: 0.6rem;
    background: var(--surface-input);
    border: 1px solid var(--border-strong);
    border-radius: 999px;
    overflow: hidden;
  }

  .fill {
    height: 100%;
    background: var(--accent);
    transition: width 0.3s ease;
  }
</style>
