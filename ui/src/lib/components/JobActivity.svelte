<script lang="ts">
  import type { Job } from '../api/types';
  import { formatPercent } from '../format';
  import { REVIEW_TASKS } from '../jobs/params';
  import { chainSummary, jobProgressLabel, stateLabel, taskLabel } from '../labels';
  import { tabOf } from '../stage/line';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  let { job, queued, onOpen }: { job: Job; queued: number; onOpen: () => void } = $props();
  let cancelling = $state(false);
  const summary = $derived(chainSummary(job.then));
  const progress = $derived(
    job.progress?.label ? jobProgressLabel(job.progress.label) : stateLabel(job.state)
  );
  const fraction = $derived(job.progress?.fraction ?? 0);

  async function cancel() {
    cancelling = true;
    if (!(await jobs.cancel(job.id, t('errorCancel')))) cancelling = false;
  }
</script>

<div
  class="activity"
  data-kind={REVIEW_TASKS.includes(job.task) ? 'review' : tabOf(job)}
  data-state={job.state}
>
  <button
    type="button"
    class="activity-pill"
    style:--progress={fraction}
    title={[taskLabel(job.task), progress, summary].filter(Boolean).join(' · ')}
    onclick={onOpen}
  >
    <span class="ring" aria-hidden="true"></span>
    <span class="activity-text" class:with-plan={summary}>
      <b>{taskLabel(job.task)}</b>
      <span>{progress}</span>
      {#if summary}<span class="activity-plan">{summary}</span>{/if}
    </span>
    <span class="num">{formatPercent(fraction, language.current)}</span>
    {#if queued > 0}
      <span
        class="activity-queue num"
        aria-label={t('activityQueue', { count: queued })}
        title={t('activityQueue', { count: queued })}
      >
        {queued}
      </span>
    {/if}
  </button>
  <button
    type="button"
    class="icon-btn activity-stop"
    aria-label={t('activityCancel')}
    title={t('activityCancel')}
    disabled={cancelling}
    onclick={cancel}
  >
    <Icon name="close" />
  </button>
</div>
