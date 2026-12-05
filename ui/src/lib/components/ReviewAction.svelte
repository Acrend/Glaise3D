<script lang="ts">
  import type { Job } from '../api/types';
  import { imageOf, jobPrompt, referenceOf, viewsOf } from '../jobs/inspect';
  import { MODEL_REVIEW_TASK, REVIEW_TASK, modelReviewParams, reviewParams } from '../jobs/params';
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
    const params = model
      ? modelReviewParams(
          target.path,
          reference?.image ?? null,
          reference?.request ?? null,
          language.current
        )
      : reviewParams(target.path, jobPrompt(job), language.current);
    asking = true;
    try {
      await jobs.create(task, params, t('errorCreate'));
    } finally {
      asking = false;
    }
  }
</script>

{#if target && system.offers(task)}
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
{/if}
