<script lang="ts">
  import TaskModelSelect from './TaskModelSelect.svelte';
  import type { Job } from '../api/types';
  import { imageOf, jobPrompt, referenceOf, viewsOf } from '../jobs/inspect';
  import {
    MODEL_REVIEW_TASK,
    REVIEW_TASK,
    modelReviewParams,
    reviewLanguage,
    reviewParams
  } from '../jobs/params';
  import { latestReview } from '../jobs/review';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';

  let { job, model = false }: { job: Job; model?: boolean } = $props();

  const task = $derived(model ? MODEL_REVIEW_TASK : REVIEW_TASK);
  const overBudget = $derived(system.overBudget(task));
  const target = $derived(model ? viewsOf(job) : imageOf(job));
  const reviewed = $derived(target && latestReview(jobs.list, target.path));
  let asking = $state(false);

  async function ask() {
    if (!target || overBudget || asking) return;
    const reference = model ? referenceOf(job, jobs.list) : null;
    const locale = reviewLanguage(language.current, system.schema(task));
    const params = model
      ? modelReviewParams(target.path, reference?.image ?? null, reference?.request ?? null, locale)
      : reviewParams(target.path, jobPrompt(job), locale);
    asking = true;
    try {
      await jobs.create(task, params, t('errorCreate'));
    } finally {
      asking = false;
    }
  }
</script>

{#if target && system.offers(task)}
  <div class="review-action">
    <TaskModelSelect {task} compact disabled={asking} />
    <button class="btn ghost" type="button" disabled={overBudget || asking} onclick={ask}>
      {t(
        overBudget
          ? 'modelDoesNotFit'
          : reviewed
            ? 'reviewAgain'
            : model
              ? 'modelReviewAsk'
              : 'reviewAsk'
      )}
    </button>
  </div>
{/if}

<style>
  /* The model of the review sits on the row of its button, as wide as its name. */
  .review-action {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }
</style>
