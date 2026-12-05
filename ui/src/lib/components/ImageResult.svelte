<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { imageOf, jobFileName, jobPrompt } from '../jobs/inspect';
  import {
    IMAGE_TASK,
    IMPORT_TASK,
    PRESETS,
    RESOLUTIONS,
    SHAPE_TASK,
    draftOf,
    shapeParams,
    type Preset,
    type Resolution
  } from '../jobs/params';
  import { PRESET_LABELS } from '../labels';
  import { imageDraft } from '../state/draft.svelte';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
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

  <!-- Only for an image a model made: a brought picture has no settings to take up again. -->
  {#if job.task === IMAGE_TASK}
    <div>
      <button class="button" type="button" onclick={reuse}>{t('reuseSettings')}</button>
    </div>
  {/if}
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
</style>
