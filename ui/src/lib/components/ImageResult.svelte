<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { imageOf, jobPrompt } from '../jobs/inspect';
  import {
    PRESETS,
    RESOLUTIONS,
    SHAPE_TASK,
    shapeParams,
    type Preset,
    type Resolution
  } from '../jobs/params';
  import { jobs } from '../state/jobs.svelte';
  import type { MessageKey } from '../i18n';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';

  let { job }: { job: Job } = $props();

  const PRESET_LABELS: Record<Preset, MessageKey> = {
    all_round: 'presetAllRound',
    game: 'presetGame'
  };

  let resolution = $state<Resolution>(1024);
  let preset = $state<Preset>('all_round');
  let sending = $state(false);

  const image = $derived(imageOf(job));
  const prompt = $derived(jobPrompt(job));
  const offered = $derived(system.offers(SHAPE_TASK));

  async function makeModel(event: SubmitEvent) {
    event.preventDefault();
    if (!image || sending) return;
    sending = true;
    await jobs.create(SHAPE_TASK, shapeParams(image.path, resolution, preset), t('errorCreate'));
    sending = false;
  }
</script>

{#if image}
  <img
    class="picture"
    src={fileUrl(image.path)}
    alt={prompt ? t('imageAlt', { prompt }) : t('imageAltPlain')}
  />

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
