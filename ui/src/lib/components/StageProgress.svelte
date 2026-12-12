<script lang="ts">
  import type { Job } from '../api/types';
  import { formatPercent } from '../format';
  import { chainSummary, jobProgressLabel, taskLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';

  let { job }: { job: Job } = $props();
  let cancelling = $state(false);
  const summary = $derived(chainSummary(job.then));
  const progress = $derived(job.progress);

  async function cancel() {
    cancelling = true;
    if (!(await jobs.cancel(job.id, t('errorCancel')))) cancelling = false;
  }
</script>

<div class="pending">
  <span class="pending-ring" aria-hidden="true"></span>
  <b>{taskLabel(job.task)}</b>
  {#if summary}<p class="hint">{summary}</p>{/if}
  {#if job.state === 'queued'}
    <p>{t('queuedExplanation')}</p>
    <div class="bar" role="progressbar" aria-label={t('progressLabel')}></div>
  {:else if progress}
    <div class="pending-progress">
      <p class="progress-label">
        <span>{jobProgressLabel(progress.label)}</span>
        {#if progress.total > 0}
          <span class="num">
            {t('stepCounter', { step: progress.step, total: progress.total })}
          </span>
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
        <div class="fill" style:width={`${Math.round(progress.fraction * 100)}%`}></div>
      </div>
      <p class="hint num">{formatPercent(progress.fraction, language.current)}</p>
    </div>
  {:else}
    <div class="bar" role="progressbar" aria-label={t('progressLabel')}></div>
  {/if}
  <button class="btn ghost" type="button" disabled={cancelling} onclick={cancel}>
    {t(cancelling ? 'cancelling' : 'cancel')}
  </button>
</div>
