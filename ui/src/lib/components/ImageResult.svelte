<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { imageOf, jobFileName, jobPrompt } from '../jobs/inspect';
  import {
    IMAGE_TASK,
    IMPORT_TASK,
    PRESETS,
    RESOLUTIONS,
    REVIEW_TASK,
    SHAPE_TASK,
    draftOf,
    reviewParams,
    shapeParams,
    type Preset,
    type Resolution
  } from '../jobs/params';
  import { latestReview, verdictOf } from '../jobs/review';
  import { PRESET_LABELS, verdictLabel } from '../labels';
  import { imageDraft } from '../state/draft.svelte';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';

  let { job }: { job: Job } = $props();

  let resolution = $state<Resolution>(1024);
  let preset = $state<Preset>('all_round');
  let sending = $state(false);

  const image = $derived(imageOf(job));
  const prompt = $derived(jobPrompt(job));
  const fileName = $derived(jobFileName(job));
  const alt = $derived(
    job.task === IMPORT_TASK
      ? fileName
        ? t('importedAlt', { name: fileName })
        : t('importedAltPlain')
      : prompt
        ? t('imageAlt', { prompt })
        : t('imageAltPlain')
  );
  const offered = $derived(system.offers(SHAPE_TASK));
  // The latest review of this picture among the loaded jobs, to read it again without looking
  // for it in the history.
  const reviewed = $derived(image ? latestReview(jobs.list, image.path) : null);
  let asking = $state(false);

  /** Asks a vision model to look at the picture; the review becomes the selected job. */
  async function askReview() {
    if (!image || asking) return;
    asking = true;
    const params = reviewParams(image.path, prompt, language.current);
    await jobs.create(REVIEW_TASK, params, t('errorCreate'));
    asking = false;
  }

  /** Puts what made this image back in the Create panel, ready to be changed and run again. */
  function reuse() {
    imageDraft.fill(draftOf(job.params, job.result?.metadata));
    // The panel may be far above on a phone: going to its first field shows where it went.
    document.getElementById('prompt')?.focus();
  }

  async function makeModel(event: SubmitEvent) {
    event.preventDefault();
    if (!image || sending) return;
    sending = true;
    await jobs.create(SHAPE_TASK, shapeParams(image.path, resolution, preset), t('errorCreate'));
    sending = false;
  }
</script>

{#if image}
  <img class="picture" src={fileUrl(image.path)} {alt} />

  <form class="make" onsubmit={makeModel}>
    <div>
      <label for="resolution">{t('resolutionLabel')}</label>
      <select id="resolution" bind:value={resolution}>
        {#each RESOLUTIONS as option (option)}
          <option value={option}>{option}</option>
        {/each}
      </select>
    </div>
    <div>
      <label for="preset">{t('presetLabel')}</label>
      <select id="preset" bind:value={preset}>
        {#each PRESETS as option (option)}
          <option value={option}>{t(PRESET_LABELS[option])}</option>
        {/each}
      </select>
    </div>
    <button
      class="button primary"
      type="submit"
      disabled={!offered || sending}
      aria-describedby="make-blocker"
    >
      {t('makeModel')}
    </button>
  </form>
  <p id="make-blocker" class="hint">{offered ? '' : t('noWorkerForModel')}</p>

  {#if reviewed}
    <p class="reviewed">
      <span>{t('reviewLatest', { score: reviewed.review.score })}</span>
      <span class="hint">{verdictLabel(verdictOf(reviewed.review.score))}</span>
      <button class="link" type="button" onclick={() => jobs.select(reviewed.job.id)}>
        {t('reviewOpen')}
      </button>
    </p>
  {/if}

  <div class="more">
    <!-- Offered only when a judge is there: without one the button would be a dead end. -->
    {#if system.offers(REVIEW_TASK)}
      <button class="button" type="button" onclick={askReview} disabled={asking}>
        {reviewed ? t('reviewAgain') : t('reviewAsk')}
      </button>
    {/if}
    <!-- Only for an image a model made: a brought picture has no settings to take up again. -->
    {#if job.task === IMAGE_TASK}
      <button class="button" type="button" onclick={reuse}>{t('reuseSettings')}</button>
    {/if}
  </div>
{/if}

<style>
  .picture {
    display: block;
    width: 100%;
    max-height: 70vh;
    object-fit: contain;
    background: var(--surface-input);
    border: 1px solid var(--border);
    border-radius: var(--radius);
  }

  .make {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: var(--space-3);
  }

  .make select {
    width: auto;
    min-width: 7rem;
  }

  .more,
  .reviewed {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: var(--space-2) var(--space-3);
  }

  .link {
    padding: 0;
    background: none;
    border: 0;
    color: var(--accent);
    font: inherit;
    text-decoration: underline;
    cursor: pointer;
  }
</style>
