<script lang="ts">
  import { ANIMATION_TASK, IMAGE_TASKS, MODEL_TASKS, REVIEW_TASKS, RIG_TASK } from '../jobs/params';
  import { jobSummary, taskLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import AnimationResult from './AnimationResult.svelte';
  import ImageResult from './ImageResult.svelte';
  import ModelResult from './ModelResult.svelte';
  import ReviewResult from './ReviewResult.svelte';
  import RigResult from './RigResult.svelte';
  import StageFailure from './StageFailure.svelte';
  import StageProgress from './StageProgress.svelte';
  import StateBadge from './StateBadge.svelte';

  const job = $derived(jobs.selected);
</script>

<section class="panel" aria-labelledby="stage-title">
  <h2 id="stage-title">{t('stageTitle')}</h2>

  {#if !job}
    <div class="empty">
      <p class="empty-title">{t('stageEmptyTitle')}</p>
      <p class="hint">{t('stageEmpty')}</p>
    </div>
  {:else}
    <div class="head">
      <p class="what">
        <strong>{taskLabel(job.task)}</strong>
        <span class="summary">{jobSummary(job, jobs.list)}</span>
      </p>
      <!-- Stays in the page while the state changes, so that assistive technology announces it. -->
      <p aria-live="polite"><StateBadge state={job.state} /></p>
    </div>

    <!-- A new job gets fresh component state (for example "cancel already requested"). -->
    {#key job.id}
      {#if job.state === 'queued' || job.state === 'running'}
        <StageProgress {job} />
      {:else if job.state === 'succeeded'}
        {#if IMAGE_TASKS.includes(job.task)}
          <ImageResult {job} />
        {:else if MODEL_TASKS.includes(job.task)}
          <ModelResult {job} />
        {:else if REVIEW_TASKS.includes(job.task)}
          <ReviewResult {job} />
        {:else if job.task === RIG_TASK}
          <RigResult {job} />
        {:else if job.task === ANIMATION_TASK}
          <AnimationResult {job} />
        {/if}
      {:else}
        <StageFailure {job} />
      {/if}
    {/key}
  {/if}
</section>

<style>
  .head {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: var(--space-2) var(--space-4);
  }

  .what {
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  .summary {
    color: var(--text-muted);
    overflow-wrap: anywhere;
  }

  .empty {
    padding: var(--space-6) var(--space-3);
    text-align: center;
  }

  .empty-title {
    font-weight: 600;
  }
</style>
