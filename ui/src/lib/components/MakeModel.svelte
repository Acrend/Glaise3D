<script lang="ts">
  import type { Job } from '../api/types';
  import { imageOf } from '../jobs/inspect';
  import {
    PRESETS,
    RESOLUTIONS,
    SHAPE_TASK,
    shapeParams,
    type Preset,
    type Resolution
  } from '../jobs/params';
  import { PRESET_LABELS } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';

  let { job, inModel = false }: { job: Job; inModel?: boolean } = $props();
  let resolution = $state<Resolution>(1024);
  let preset = $state<Preset>('all_round');
  let sending = $state(false);
  const image = $derived(imageOf(job));
  const offered = $derived(system.offers(SHAPE_TASK));

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (!image || !offered || sending) return;
    sending = true;
    try {
      await jobs.create(SHAPE_TASK, shapeParams(image.path, resolution, preset), t('errorCreate'));
    } finally {
      sending = false;
    }
  }
</script>

<form class="rig-card" id="make-3d" onsubmit={submit}>
  <h3>{t(inModel ? 'newVariant' : 'makeModel')}</h3>
  <div class="grid2">
    <div class="field">
      <label class="label" for="resolution">{t('resolutionLabel')}</label>
      <select id="resolution" bind:value={resolution}>
        {#each RESOLUTIONS as option (option)}<option value={option}>{option}</option>{/each}
      </select>
    </div>
    <div class="field">
      <label class="label" for="preset">{t('presetLabel')}</label>
      <select id="preset" bind:value={preset}>
        {#each PRESETS as option (option)}<option value={option}>
            {t(PRESET_LABELS[option])}
          </option>{/each}
      </select>
    </div>
  </div>
  <button
    class="btn primary"
    type="submit"
    disabled={!offered || sending}
    aria-describedby="make-blocker"
  >
    {t('makeModel')}
  </button>
  <p id="make-blocker" class="hint">{offered ? '' : t('noWorkerForModel')}</p>
</form>
